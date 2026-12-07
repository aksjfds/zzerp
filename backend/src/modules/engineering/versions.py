from copy import deepcopy

from database import SessionLocal
from domain.engineering_products import validate_expected_revision
from domain.models import BomItemCommand
from domain.time import utc_now
from schemas.engineering import ProcessFlowPayload
from sqlalchemy.exc import IntegrityError

from modules.engineering.command_support import (
    VersionUsage,
    command_result,
    ensure_version_exists,
    require_editable_design,
)
from modules.engineering.persistence import ProductVersion
from modules.engineering.product_reference_api import product_design_values
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.routing import validate_nodes
from modules.engineering.support import empty_process_flow, raise_integrity_error, validated_flow
from modules.errors import DomainError, product_not_found


def create_product_version(
    product_id: int,
    expected_revision: int,
    version_value: str,
    source_version: int,
    *, change_note: str = '', version_usage: VersionUsage,
) -> dict:
    value = version_value.strip()
    if not value or len(value) > 100:
        raise DomainError("version_value_invalid", "版本须为1–100个字符", path="version_value")
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, expected_revision)

            ensure_version_exists(product, source_version)
            next_version = max(item.version for item in product.versions) + 1
            product.versions.append(ProductVersion(
                version=next_version, value=value, source_version=source_version, change_note=change_note,
            ))
            repository.flush()
            source_items = [
                item
                for item in product.bom_items
                if item.product_version == source_version
            ]
            copied_items = repository.replace_bom(
                product,
                next_version,
                [
                    BomItemCommand(
                        id=None,
                        part_name=item.part_name,
                        part_no=item.part_no,
                        pcs=item.pcs,
                        remark=item.remark,
                    )
                    for item in source_items
                ],
            )
            repository.flush()
            source_flow = next((item for item in product.process_flows if item.product_version == source_version), None)
            copied_by_number = {item.part_no: item.id for item in copied_items}
            bom_id_map = {item.id: copied_by_number[item.part_no] for item in source_items}
            if source_flow is not None:
                def copy_drawing(drawing):
                    copied = ProcessFlowPayload.model_validate(deepcopy(drawing))
                    for node in copied.nodes:
                        if node.type == 'part':
                            node.bom_item_id = bom_id_map[node.bom_item_id]
                    return validate_nodes(session, product.id, next_version, copied).model_dump(exclude_none=True)

                repository.set_process_flow(product, next_version, copy_drawing(source_flow.flow_json))
                if source_flow.draft_flow_json is not None:
                    repository.set_process_flow_draft(product, next_version, copy_drawing(source_flow.draft_flow_json))
            else:
                repository.set_process_flow(product, next_version, empty_process_flow())
            product.revision += 1
            product.updated_at = utc_now()
            return command_result(repository, product, next_version, locked_versions=version_usage(session, product_id))
    except IntegrityError as exc:
        raise_integrity_error(exc)


def change_product_version_state(product_id, version, payload, *, version_usage, validate_routes):
    with SessionLocal.begin() as session:
        repository = EngineeringProductRepository(session)
        product = repository.get(product_id)
        if product is None:
            raise product_not_found()
        session.refresh(product, with_for_update=True)
        validate_expected_revision(product.revision, payload.expected_revision)
        record = ensure_version_exists(product, version)
        now = utc_now()
        locked_versions = version_usage(session, product_id)
        if payload.action == 'publish':
            require_editable_design(locked_versions, record)
            flow, bom = product_design_values(record)
            if record.process_flow.draft_flow_json is not None:
                raise DomainError('product_flow_draft_pending', '请先保存正式流程图，再发布版本', status_code=409)
            drawing = validate_nodes(session, product_id, version, ProcessFlowPayload.model_validate(flow), editing=True)
            validate_routes(validated_flow(drawing), bom)
            record.published_at = now
        elif record.status == 'published':
            record.disabled_at = now
        else:
            raise DomainError('product_version_disable_status', '仅已发布的版本可以停用', status_code=409)
        product.revision += 1
        product.updated_at = now
        return command_result(repository, product, version, locked_versions=locked_versions)

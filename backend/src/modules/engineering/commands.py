from database import SessionLocal
from domain.engineering_products import (
    validate_bom_identity,
    validate_expected_revision,
)
from domain.time import utc_now
from schemas.engineering import (
    AssemblyBomLabels,
    BomItemPayload,
    CreateProductPayload,
    ProcessFlowDrawing,
    ProcessFlowPayload,
    UpdateAssemblyBomPayload,
    UpdateProductPayload,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from modules.engineering.command_support import (
    VersionUsage,
    command_result,
    ensure_version_exists,
    require_editable_design,
)
from modules.engineering.persistence import Product, ProductVersion
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.routing import (
    assembly_generation_routes,
    ensure_bom_nodes_retained,
    validate_nodes,
)
from modules.engineering.support import (
    bom_commands,
    empty_process_flow,
    raise_integrity_error,
    raise_stale_data_error,
    validated_flow,
)
from modules.errors import DomainError, product_not_found
from modules.sales.customer_api import resolve_customer


def create_product(payload: CreateProductPayload) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            items = bom_commands(payload.bom_items)
            validate_bom_identity(items, existing_ids=set())
            customer = resolve_customer(
                session,
                payload.customer_id,
                payload.customer_name,
                allow_create=True,
            )
            product = Product(
                customer_id=customer.id,
                product_name=payload.product_name,
                factory_code=payload.factory_code,
                customer_code=payload.customer_code,
            )
            product.versions.append(ProductVersion(version=1, value=payload.version_value))
            repository.add(product)
            repository.flush()
            repository.replace_bom(product, product.version, items)
            repository.set_process_flow(product, product.version, empty_process_flow())
            return command_result(repository, product)
    except IntegrityError as exc:
        raise_integrity_error(exc)


def update_product_info(
    product_id: int,
    payload: UpdateProductPayload,
    *, version_usage: VersionUsage,
) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, payload.expected_revision)
            if payload.product_version is not None:
                ensure_version_exists(product, payload.product_version)
            require_editable_design(version_usage(session, product_id))
            customer = resolve_customer(
                session,
                payload.customer_id,
                payload.customer_name,
                allow_create=True,
            )
            unchanged = (
                product.customer_id == customer.id
                and product.product_name == payload.product_name
                and product.factory_code == payload.factory_code
                and product.customer_code == payload.customer_code
            )
            if unchanged:
                return command_result(repository, product, payload.product_version)
            product.customer_id = customer.id
            product.product_name = payload.product_name
            product.factory_code = payload.factory_code
            product.customer_code = payload.customer_code
            product.updated_at = utc_now()
            product.revision += 1
            return command_result(repository, product, payload.product_version)
    except IntegrityError as exc:
        raise_integrity_error(exc)
    except StaleDataError as exc:
        raise_stale_data_error(exc)

def replace_product_bom(
    product_id: int,
    expected_revision: int,
    product_version: int,
    items: list[BomItemPayload],
    *, version_usage: VersionUsage,
) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, expected_revision)
            ensure_version_exists(product, product_version)
            locked_versions = version_usage(session, product_id)
            require_editable_design(locked_versions, product_version)
            commands = bom_commands(items)
            retained_ids = validate_bom_identity(
                commands,
                {item.id for item in product.bom_items if item.product_version == product_version},
            )
            ensure_bom_nodes_retained(product, product_version, retained_ids)
            repository.replace_bom(product, product_version, commands)
            product.updated_at = utc_now()
            product.revision += 1
            return command_result(repository, product, product_version, locked_versions=locked_versions)
    except IntegrityError as exc:
        raise_integrity_error(exc)
    except StaleDataError as exc:
        raise_stale_data_error(exc)


def update_assembly_bom(product_id: int, payload: UpdateAssemblyBomPayload, *, version_usage: VersionUsage) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, payload.expected_revision)
            ensure_version_exists(product, payload.product_version)
            locked_versions = version_usage(session, product_id)
            require_editable_design(locked_versions, payload.product_version)
            record = repository.process_flow_for_update(product, payload.product_version)
            if record is None:
                raise DomainError('assembly_bom_missing', '当前版本暂无正式装配体', status_code=409)
            flow = ProcessFlowPayload.model_validate(record.flow_json)
            generators = assembly_generation_routes(flow)
            changes = {item.node_id: item.model_dump(exclude={'node_id'}, exclude_none=True) for item in payload.items}
            if len(changes) != len(payload.items) or any(not values for values in changes.values()):
                raise DomainError('assembly_bom_invalid', '请提交不重复的装配体及有效修改', path='items')
            if changes.keys() - generators.keys():
                raise DomainError('assembly_bom_changed', '装配体已随正式流程变化，请刷新后重试', status_code=409)
            previous = flow.assembly_bom_labels or {}
            labels = dict(previous)
            for node_id, values in changes.items():
                current = labels.get(node_id, AssemblyBomLabels()).model_dump(exclude_none=True)
                labels[node_id] = AssemblyBomLabels.model_validate(current | values)
            if labels != previous:
                flow.assembly_bom_labels = labels
                record.flow_json = flow.model_dump(exclude_none=True)
                product.updated_at = utc_now()
                product.revision += 1
            return command_result(repository, product, payload.product_version, locked_versions=locked_versions)
    except IntegrityError as exc:
        raise_integrity_error(exc)
    except StaleDataError as exc:
        raise_stale_data_error(exc)


def update_product_process_flow(
    product_id: int,
    expected_revision: int,
    product_version: int,
    process_flow: ProcessFlowDrawing,
    *, version_usage: VersionUsage,
) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, expected_revision)
            ensure_version_exists(product, product_version)
            locked_versions = version_usage(session, product_id)
            require_editable_design(locked_versions, product_version)
            process_flow = validate_nodes(session, product.id, product_version, process_flow)
            validated = validated_flow(process_flow)
            repository.set_process_flow(
                product,
                product_version,
                validated,
            )
            repository.flush()
            product.updated_at = utc_now()
            product.revision += 1
            return command_result(repository, product, product_version, locked_versions=locked_versions)
    except IntegrityError as exc:
        raise_integrity_error(exc)
    except StaleDataError as exc:
        raise_stale_data_error(exc)


def save_product_process_flow_draft(
    product_id: int,
    expected_revision: int,
    product_version: int,
    process_flow: ProcessFlowDrawing,
    *, version_usage: VersionUsage,
) -> dict:
    try:
        with SessionLocal.begin() as session:
            repository = EngineeringProductRepository(session)
            product = repository.get(product_id)
            if product is None:
                raise product_not_found()
            session.refresh(product, with_for_update=True)
            validate_expected_revision(product.revision, expected_revision)
            ensure_version_exists(product, product_version)
            locked_versions = version_usage(session, product_id)
            require_editable_design(locked_versions, product_version)
            process_flow = validate_nodes(session, product.id, product_version, process_flow)
            validated = validated_flow(process_flow)
            repository.set_process_flow_draft(product, product_version, validated)
            repository.flush()
            product.updated_at = utc_now()
            product.revision += 1
            return command_result(repository, product, product_version, locked_versions=locked_versions)
    except IntegrityError as exc:
        raise_integrity_error(exc)
    except StaleDataError as exc:
        raise_stale_data_error(exc)

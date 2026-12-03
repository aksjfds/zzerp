from database import SessionLocal
from domain.time import business_iso
from sqlalchemy import select

from modules.engineering.command_support import VersionUsage
from modules.engineering.mapper import (
    serialize_product_detail,
    serialize_product_summary,
)
from modules.engineering.persistence import Product, ProductVersion
from modules.engineering.product_reference_api import get_product_design_readinesses, get_version_design_readinesses
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.support import empty_process_flow
from modules.errors import product_not_found
from modules.sales.customer_api import customer_names_by_ids


def list_products(
    page: int,
    page_size: int,
    keyword: str | None = None,
    customer_id: int | None = None, table_filters=None, *, include_versions: bool = False,
) -> tuple[list[dict], int]:
    with SessionLocal() as session:
        repository = EngineeringProductRepository(session)
        products_with_counts = repository.list_with_bom_counts(
            (page - 1) * page_size, page_size, keyword, customer_id,
            table_filters=table_filters, include_versions=include_versions,
        )
        customer_names = customer_names_by_ids(
            session,
            {product.customer_id for product, _, _ in products_with_counts},
        )
        readiness = get_version_design_readinesses(
            session,
            {(product.id, version.version) for product, _, version in products_with_counts},
        )
        data = []
        for product, bom_count, version in products_with_counts:
            design = readiness[(product.id, version.version)]
            data.append(serialize_product_summary(
                product,
                bom_count,
                customer_names[product.customer_id],
                version=version,
                design_ready=design.ready,
                design_ready_reason=design.reason,
            ))
        return data, repository.count(keyword, customer_id, include_versions=include_versions)


def get_product(
    product_id: int,
    version: int | None,
    *, version_usage: VersionUsage,
) -> dict:
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        product = EngineeringProductRepository(session).get(product_id)
        if product is None:
            raise product_not_found()
        requested_version = version or product.version
        version_record = next((item for item in product.versions if item.version == requested_version), None)
        if version_record is None:
            raise product_not_found()
        customer_names = customer_names_by_ids(session, {product.customer_id})
        readiness = get_product_design_readinesses(session, [product], {product.id: requested_version})[product.id]
        locked_versions = version_usage(session, product_id)
        return serialize_product_detail(
            session,
            product,
            empty_process_flow(),
            requested_version,
            customer_name=customer_names[product.customer_id],
            design_ready=readiness.ready,
            design_ready_reason=readiness.reason,
            base_info_editable=not locked_versions,
            version_editable=version_record.status == 'draft' and requested_version not in locked_versions,
        )


def list_selectable_product_versions(product_id: int) -> list[dict[str, int | str]]:
    with SessionLocal() as session:
        if session.get(Product, product_id) is None:
            raise product_not_found()
        choices = session.execute(select(ProductVersion.version, ProductVersion.value).where(
            ProductVersion.product_id == product_id,
            ProductVersion.published_at.is_not(None),
            ProductVersion.disabled_at.is_(None),
        ).order_by(ProductVersion.version.desc()))
        return [{'version': version, 'value': value} for version, value in choices]


def list_managed_product_versions(product_id: int, *, lock_references) -> list[dict]:
    with SessionLocal() as session:
        if session.get(Product, product_id) is None:
            raise product_not_found()
        versions = session.scalars(select(ProductVersion).where(
            ProductVersion.product_id == product_id,
        ).order_by(ProductVersion.version.desc())).all()
        references = lock_references(session, product_id)
        return [{
            'version': row.version,
            'value': row.value,
            'status': row.status,
            'source_version': row.source_version,
            'change_note': row.change_note,
            'created_at': business_iso(row.created_at),
            'published_at': business_iso(row.published_at),
            'disabled_at': business_iso(row.disabled_at),
            'locking_plans': references.get(row.version, []),
        } for row in versions]

from database import SessionLocal

from modules.engineering.command_support import VersionUsage
from modules.engineering.mapper import (
    serialize_product_detail,
    serialize_product_summary,
)
from modules.engineering.product_reference_api import get_product_design_readinesses
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.support import empty_process_flow
from modules.errors import product_not_found
from modules.sales.customer_api import customer_names_by_ids


def list_products(
    page: int,
    page_size: int,
    keyword: str | None = None,
    customer_id: int | None = None, table_filters=None,
) -> tuple[list[dict], int]:
    with SessionLocal() as session:
        repository = EngineeringProductRepository(session)
        products_with_counts = repository.list_with_bom_counts(
            (page - 1) * page_size, page_size, keyword, customer_id, table_filters=table_filters
        )
        customer_names = customer_names_by_ids(
            session,
            {product.customer_id for product, _, _ in products_with_counts},
        )
        readiness = get_product_design_readinesses(
            session,
            [product for product, _, _ in products_with_counts],
        )
        data = [
            serialize_product_summary(
                product,
                bom_count,
                customer_names[product.customer_id],
                version_value=value,
                design_ready=readiness[product.id].ready,
                design_ready_reason=readiness[product.id].reason,
            )
            for product, bom_count, value in products_with_counts
        ]
        return data, repository.count(keyword, customer_id)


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
        available_versions = {item.version for item in product.versions}
        if requested_version not in available_versions:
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
            version_editable=requested_version not in locked_versions,
        )


def list_product_versions(product_id: int) -> list[dict[str, int | str]]:
    with SessionLocal() as session:
        product = EngineeringProductRepository(session).get(product_id)
        if product is None:
            raise product_not_found()
        return [{"version": item.version, "value": item.value}
                for item in sorted(product.versions, key=lambda item: item.version, reverse=True)]

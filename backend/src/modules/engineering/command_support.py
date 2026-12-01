from collections.abc import Callable

from sqlalchemy.orm import Session

from modules.engineering.mapper import serialize_product_detail
from modules.engineering.persistence import Product
from modules.engineering.product_reference_api import get_product_design_readinesses
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.support import empty_process_flow
from modules.errors import DomainError, product_not_found
from modules.sales.customer_api import customer_names_by_ids

VersionUsage = Callable[[Session, int], set[int]]


def require_editable_design(locked_versions: set[int], version: int | None = None) -> None:
    if version is None and locked_versions:
        raise DomainError('product_base_locked', '已有确认计划使用该产品，基础信息已锁定', status_code=409)
    if version in locked_versions:
        raise DomainError('product_version_locked', '该版本已被确认计划锁定，请新增版本后修改', status_code=409)


def command_result(
    repository: EngineeringProductRepository,
    product: Product,
    requested_version: int | None = None,
    *, locked_versions: set[int] | None = None,
) -> dict:
    repository.flush()
    customer_names = customer_names_by_ids(
        repository.session,
        {product.customer_id},
    )
    readiness = get_product_design_readinesses(
        repository.session, [product], {product.id: requested_version or product.version},
    )[product.id]
    return serialize_product_detail(
        repository.session,
        product,
        empty_process_flow(),
        requested_version,
        customer_name=customer_names[product.customer_id],
        design_ready=readiness.ready,
        design_ready_reason=readiness.reason,
        base_info_editable=not locked_versions,
        version_editable=(requested_version or product.version) not in (locked_versions or set()),
    )


def product_versions(product: Product) -> set[int]:
    return {item.version for item in product.versions}


def ensure_version_exists(product: Product, product_version: int) -> None:
    if product_version not in product_versions(product):
        raise product_not_found()

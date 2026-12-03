from collections.abc import Callable

from sqlalchemy.orm import Session

from modules.engineering.mapper import serialize_product_detail
from modules.engineering.persistence import Product, ProductVersion
from modules.engineering.product_reference_api import get_product_design_readinesses
from modules.engineering.repository import EngineeringProductRepository
from modules.engineering.support import empty_process_flow
from modules.errors import DomainError
from modules.sales.customer_api import customer_names_by_ids

VersionUsage = Callable[[Session, int], set[int]]


def require_editable_design(locked_versions: set[int], version: ProductVersion | None = None) -> None:
    if version is None:
        if not locked_versions:
            return
        raise DomainError('product_base_locked', '已有确认计划使用该产品，基础信息已锁定', status_code=409)
    if version.version in locked_versions:
        raise DomainError('product_version_locked', '该版本已被确认计划锁定，请新增版本后修改', status_code=409)
    if version.status != 'draft':
        raise DomainError('product_version_readonly', '已发布或停用的版本只能查看，请新增版本后修改', status_code=409)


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
    version = ensure_version_exists(product, requested_version or product.version)
    readiness = get_product_design_readinesses(repository.session, [product], {product.id: version.version})[product.id]
    return serialize_product_detail(
        repository.session,
        product,
        empty_process_flow(),
        requested_version,
        customer_name=customer_names[product.customer_id],
        design_ready=readiness.ready,
        design_ready_reason=readiness.reason,
        base_info_editable=not locked_versions,
        version_editable=version.status == 'draft' and version.version not in (locked_versions or set()),
    )


def ensure_version_exists(product: Product, product_version: int) -> ProductVersion:
    for version in product.versions:
        if version.version == product_version:
            return version
    raise DomainError('product_version_missing', '所选产品版本不存在', path='version', status_code=404)

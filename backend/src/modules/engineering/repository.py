from uuid import uuid4

from domain.models import BomItemCommand
from query_filters import time_ordering
from schemas.engineering import ProcessFlowPayload
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from modules.engineering.persistence import (
    Product,
    ProductBom,
    ProductProcessFlow,
    ProductVersion,
)
from modules.engineering.routing import assembly_generation_routes, synchronize_routes
from modules.sales.customer_api import customer_ids_matching_name


class EngineeringProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_with_bom_counts(
        self,
        offset: int = 0,
        limit: int = 50,
        keyword: str | None = None,
        customer_id: int | None = None, table_filters=None, *, include_versions: bool = False,
    ) -> list[tuple[Product, int, ProductVersion]]:
        condition = self._search_condition(keyword)
        version_condition = ProductVersion.product_id == Product.id
        if not include_versions:
            version_condition &= ProductVersion.version == Product.version
        statement = (
            select(Product, func.count(ProductBom.id), ProductVersion)
            .join(ProductVersion, version_condition)
            .outerjoin(
                ProductBom,
                (ProductBom.product_id == Product.id)
                & (ProductBom.product_version == ProductVersion.version),
            )
            .where(
                condition,
                Product.customer_id == customer_id
                if customer_id is not None
                else True,
            )
            .group_by(Product.id, ProductVersion.product_id, ProductVersion.version)
            .order_by(*time_ordering(table_filters, {'updated_at': Product.updated_at}, (
                Product.updated_at.desc(), Product.id.desc(), ProductVersion.version.desc(),
            )))
            .offset(offset)
            .limit(limit)
        )
        return [(product, count, version) for product, count, version in self.session.execute(statement).all()]

    def count(self, keyword: str | None = None, customer_id: int | None = None, *, include_versions: bool = False) -> int:
        statement = select(func.count(Product.id)).where(
            self._search_condition(keyword),
            Product.customer_id == customer_id if customer_id is not None else True,
        )
        if include_versions:
            statement = statement.join(ProductVersion, ProductVersion.product_id == Product.id)
        return self.session.scalar(statement) or 0

    def _search_condition(self, keyword: str | None):
        value = (keyword or "").strip()
        if not value:
            return True
        pattern = f"%{value}%"
        customer_ids = customer_ids_matching_name(self.session, value)
        return (
            Product.product_name.ilike(pattern)
            | Product.factory_code.ilike(pattern)
            | Product.customer_code.ilike(pattern)
            | Product.customer_id.in_(customer_ids)
        )

    def get(self, product_id: int) -> Product | None:
        statement = (
            select(Product)
            .options(
                selectinload(Product.bom_items),
                selectinload(Product.process_flows),
                selectinload(Product.versions),
            )
            .where(Product.id == product_id)
        )
        return self.session.execute(statement).scalar_one_or_none()

    def add(self, product: Product) -> None:
        self.session.add(product)

    def flush(self) -> None:
        self.session.flush()

    def replace_bom(
        self,
        product: Product,
        product_version: int,
        bom_items: list[BomItemCommand],
    ) -> list[ProductBom]:
        version_items = [
            item for item in product.bom_items if item.product_version == product_version
        ]
        existing_by_id = {item.id: item for item in version_items}
        submitted_ids = {item.id for item in bom_items if item.id is not None}

        # Free existing unique part numbers first so two rows can exchange numbers.
        token = uuid4().hex
        for item_id in submitted_ids:
            existing_by_id[item_id].part_no = f"__updating__{token}_{item_id}"
        for item in version_items:
            if item.id not in submitted_ids:
                product.bom_items.remove(item)
        self.session.flush()

        result: list[ProductBom] = []
        for index, payload in enumerate(bom_items, start=1):
            if payload.id is None:
                item = ProductBom(product_version=product_version)
                product.bom_items.append(item)
            else:
                item = existing_by_id[payload.id]
            item.part_name = payload.part_name
            item.part_no = payload.part_no
            item.pcs = payload.pcs
            item.remark = payload.remark or None
            item.sort_order = index
            result.append(item)
        self.session.flush()
        return result

    def set_process_flow(
        self, product: Product, product_version: int, flow_json: dict
    ) -> None:
        payload = ProcessFlowPayload.model_validate(flow_json)
        process_flow = self.process_flow_for_update(product, product_version)
        if process_flow is not None:
            previous = ProcessFlowPayload.model_validate(process_flow.flow_json)
            payload.assembly_bom_labels = previous.assembly_bom_labels
        if payload.assembly_bom_labels:
            generators = assembly_generation_routes(payload)
            payload.assembly_bom_labels = {key: value for key, value in payload.assembly_bom_labels.items() if key in generators} or None
        drawing = payload.model_dump(exclude_none=True)
        if process_flow is None:
            process_flow = ProductProcessFlow(product_version=product_version, flow_json=drawing)
            product.process_flows.append(process_flow)
            self.session.flush()
        else:
            process_flow.flow_json = drawing
            process_flow.draft_flow_json = None
        if product_version == product.version:
            synchronize_routes(self.session, product.id, payload)

    def set_process_flow_draft(
        self, product: Product, product_version: int, flow_json: dict | None
    ) -> None:
        process_flow = self.process_flow_for_update(product, product_version)
        if process_flow is None:
            product.process_flows.append(
                ProductProcessFlow(
                    product_version=product_version,
                    draft_flow_json=flow_json,
                )
            )
        else:
            process_flow.draft_flow_json = flow_json

    def process_flow_for_update(
        self,
        product: Product,
        product_version: int,
    ) -> ProductProcessFlow | None:
        with self.session.no_autoflush:
            stored = self.session.scalar(
                select(ProductProcessFlow)
                .where(
                    ProductProcessFlow.product_id == product.id,
                    ProductProcessFlow.product_version == product_version,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        if stored is not None and stored not in product.process_flows:
            product.process_flows.append(stored)
        return stored

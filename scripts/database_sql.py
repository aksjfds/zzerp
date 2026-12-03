"""Ordered SQL files for database rebuilds and schema checks."""

from pathlib import Path


DATABASE_DIR = Path(__file__).resolve().parents[1] / "database"
RESET_FILE = DATABASE_DIR / "drop_and_recreate_public_schema.sql"


def _files(directory: str, filenames: tuple[str, ...]) -> tuple[Path, ...]:
    return tuple(DATABASE_DIR / directory / filename for filename in filenames)


SCHEMA_FILES = _files("schema", (
    "01_departments_accounts_and_sessions.sql",
    "02_customers.sql",
    "03_products_versions_bom_and_routes.sql",
    "04_customer_orders.sql",
    "05_production_plans_and_work_orders.sql",
    "06_grinding_workers_processes_and_assignments.sql",
    "07_material_handoffs_and_department_ledger.sql",
    "08_qc_inspections_and_rework.sql",
    "09_warehouse_stock_and_handoff_allocations.sql",
    "10_purchase_orders_and_receipts.sql",
    "11_outsource_dispatches_and_returns.sql",
    "12_material_requests.sql",
    "13_cross_module_foreign_keys.sql",
))

RULE_FILES = _files("rules", (
    "01_plan_validation_and_output_limits.sql",
    "02_handoff_receipt_rules.sql",
    "03_grinding_piecework_rules.sql",
    "04_qc_inspection_and_rework_rules.sql",
    "05_warehouse_stock_rules.sql",
    "06_purchase_and_outsource_rules.sql",
    "07_operation_history_and_revocation_rules.sql",
    "08_updated_at_triggers.sql",
))

BASE_DATA_FILES = _files("seed/base", (
    "01_production_departments.sql",
    "02_development_accounts.sql",
))

DEMO_DATA_FILES = _files("seed/demo", (
    "01_grinding_and_qc_catalogs.sql",
    "02_sample_customers.sql",
    "03_engineering_products.sql",
))

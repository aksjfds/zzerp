"""Engineering use cases protected by confirmed plan version references."""

from functools import partial

from modules.engineering import api, command_api
from modules.planning.version_usage import locked_product_versions

get_product = partial(api.get_product, version_usage=locked_product_versions)
create_product_version = partial(command_api.create_product_version, version_usage=locked_product_versions)
replace_product_bom = partial(command_api.replace_product_bom, version_usage=locked_product_versions)
save_product_process_flow_draft = partial(command_api.save_product_process_flow_draft, version_usage=locked_product_versions)
update_assembly_bom = partial(command_api.update_assembly_bom, version_usage=locked_product_versions)
update_product_info = partial(command_api.update_product_info, version_usage=locked_product_versions)
update_product_process_flow = partial(command_api.update_product_process_flow, version_usage=locked_product_versions)

__all__ = [
    "create_product_version", "get_product", "replace_product_bom",
    "save_product_process_flow_draft", "update_assembly_bom", "update_product_info", "update_product_process_flow",
]

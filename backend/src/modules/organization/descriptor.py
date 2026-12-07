from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name="organization",
    public_api="modules.organization.api",
    owns=("production_department", "production_operation", "production_group", "production_workshop", "production_execution_target",
          "workshop_worker", "workshop_process"),
    collaboration_apis=("modules.organization.read_api", "modules.organization.staff_api"),
)

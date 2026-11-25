from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_warehouse',
    public_api='modules.department_warehouse.api',
    owns=(),
    collaborates_with=('planning',),
)

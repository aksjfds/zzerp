from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_cnc',
    public_api='modules.department_cnc.api',
    owns=(),
    collaborates_with=('planning',),
)

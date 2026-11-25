from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_outsource',
    public_api='modules.department_outsource.api',
    owns=(),
    collaborates_with=('planning',),
)

from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_stamp',
    public_api='modules.department_stamp.api',
    owns=(),
    collaborates_with=('planning',),
)

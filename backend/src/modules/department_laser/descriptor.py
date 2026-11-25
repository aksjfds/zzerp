from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_laser',
    public_api='modules.department_laser.api',
    owns=(),
    collaborates_with=('planning',),
)

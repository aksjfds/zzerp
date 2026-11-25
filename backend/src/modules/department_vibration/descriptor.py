from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_vibration',
    public_api='modules.department_vibration.api',
    owns=(),
    collaborates_with=('planning',),
)

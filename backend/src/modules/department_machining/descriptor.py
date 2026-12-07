from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_machining',
    public_api='modules.department_machining.api',
    owns=(),
    collaborates_with=('planning',),
)

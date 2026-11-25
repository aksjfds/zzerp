from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_assembly',
    public_api='modules.department_assembly.api',
    owns=(),
    collaborates_with=('planning',),
)

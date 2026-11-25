from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name='department_grinding',
    public_api='modules.department_grinding.api',
    owns=(),
    collaborates_with=('planning',),
)

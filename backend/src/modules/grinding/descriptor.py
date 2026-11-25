from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(name='grinding', public_api='modules.grinding.api',
    owns=('grinding_worker', 'grinding_process'), collaboration_apis=('modules.grinding.read_api',))

class ProductionScope(str):
    """Department code carried with the authenticated clerk's narrower grants."""

    def __new__(cls, department, target_codes, workshop_codes):
        scope = super().__new__(cls, department)
        scope.target_codes = frozenset(target_codes)
        scope.workshop_codes = frozenset(workshop_codes)
        return scope


def execution_scope(scope):
    return scope.target_codes if isinstance(scope, ProductionScope) else None


def workshop_scope(scope):
    return scope.workshop_codes if isinstance(scope, ProductionScope) else None

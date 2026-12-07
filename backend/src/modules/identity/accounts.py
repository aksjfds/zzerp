"""System directory changes keep historical actor IDs and invalidate sessions."""

from database import SessionLocal
from domain.permissions import DEPARTMENT_NAMES, MANAGEMENT_ROLES
from modules.errors import DomainError
from modules.identity.authentication import hash_password, serialize_user
from modules.identity.permissions import account_department, basic_permission_groups, defaults, department_permissions
from modules.identity.persistence import User
from modules.identity.repository import (
    account_execution_codes,
    account_workshop_codes,
    delete_user_sessions,
    execution_codes_projection,
    replace_execution_codes,
    replace_workshop_codes,
    workshop_codes_projection,
)
from modules.organization.read_api import execution_target_choices, workshop_choices
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError


def managed_account(user, workshops, targets):
    return serialize_user(user, workshops, targets) | {'enabled': user.enabled, 'has_password': user.password_hash is not None,
        'revision': user.revision, 'uses_default_permissions': user.permissions is None}


def account_directory():
    with SessionLocal() as session:
        users = session.execute(select(User, workshop_codes_projection(), execution_codes_projection())
            .where(User.deleted_at.is_(None)).order_by(User.id)).all()
        workshops = workshop_choices(session)
        targets = execution_target_choices(session)
        departments = []
        for code, name in DEPARTMENT_NAMES.items():
            catalogue = department_permissions(code)
            departments.append({
                'code': code,
                'name': name,
                'permissions': list(catalogue.values()),
                'basic_permission_groups': basic_permission_groups(code, catalogue),
                'supervisor': defaults(code, 'supervisor'),
                'clerk': defaults(code, 'clerk'),
                'workshops': [shop for shop in workshops if shop['department_code'] == code],
                'execution_targets': [target for target in targets if target['department_code'] == code],
            })
        return {'accounts': [managed_account(user, codes, targets) for user, codes, targets in users], 'departments': departments}


def department_login_options():
    accounts_by_department: dict[str, list[dict[str, str]]] = {code: [] for code in DEPARTMENT_NAMES}
    with SessionLocal() as session:
        accounts = session.execute(
            select(User.username, User.display_name, User.role, User.department_code)
            .where(
                User.enabled.is_(True),
                User.deleted_at.is_(None),
                User.is_system.is_(False),
                User.password_hash.is_not(None),
            )
            .order_by((User.position == 'supervisor').desc(), User.id)
        )
        for account in accounts:
            department = account_department(account)
            if department is not None and department in accounts_by_department:
                accounts_by_department[department].append({'username': account.username, 'name': account.display_name})
    return [{'code': code, 'name': name, 'accounts': accounts_by_department[code]} for code, name in DEPARTMENT_NAMES.items()]


def save_account(session, user):
    try:
        session.flush()
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, 'diag', None), 'constraint_name', None)
        if constraint == 'uq_users_active_supervisor':
            raise DomainError('account_active_supervisor', '该部门已有启用的主管账户，请先停用原主管', status_code=409) from exc
        if constraint == 'uq_users_username':
            raise DomainError('account_username_used', '该用户名已被使用', status_code=409) from exc
        raise
    return managed_account(user, account_workshop_codes(session, user), account_execution_codes(session, user))


def create_account(payload):
    if payload.department not in DEPARTMENT_NAMES or payload.position not in {'supervisor', 'clerk'}:
        raise DomainError('account_department', '请选择有效的部门和岗位')
    role = MANAGEMENT_ROLES.get(payload.department, 'production')
    with SessionLocal.begin() as session:
        user = User(
            username=payload.username,
            display_name=payload.name,
            password_hash=hash_password(payload.password),
            role=role,
            department_code=payload.department if role == 'production' else None,
            position=payload.position,
            enabled=True,
        )
        session.add(user)
        return save_account(session, user)


def locked_account(session, account_id, revision):
    user = session.scalar(select(User).where(User.id == account_id, User.deleted_at.is_(None)).with_for_update())
    if user is None:
        raise DomainError('account_missing', '账户不存在', status_code=404)
    if user.revision != revision:
        raise DomainError('account_changed', '账户已更新，请刷新后重试', status_code=409)
    return user


def change_account(session, user):
    user.revision += 1
    delete_user_sessions(session, user.id)
    return save_account(session, user)


def update_account(account_id, payload):
    with SessionLocal.begin() as session:
        user = locked_account(session, account_id, payload.revision)
        user.display_name = payload.name
        if payload.password is not None:
            if user.is_system and len(payload.password) < 12:
                raise DomainError('account_admin_password', '系统管理员密码至少需要 12 个字符')
            user.password_hash = hash_password(payload.password)
            return change_account(session, user)
        user.revision += 1
        return save_account(session, user)


def update_account_state(account_id, revision, enabled):
    with SessionLocal.begin() as session:
        user = locked_account(session, account_id, revision)
        if user.is_system:
            raise DomainError('account_system_required', '系统管理员账户不能停用')
        user.enabled = enabled
        return change_account(session, user)


def update_account_permissions(account_id, payload):
    with SessionLocal.begin() as session:
        user = locked_account(session, account_id, payload.revision)
        department = account_department(user)
        if user.is_system or department is None:
            raise DomainError('account_permission_scope', '系统管理员不参与部门业务授权')
        if payload.permissions is None:
            user.permissions = None
        else:
            allowed = department_permissions(department)
            if set(payload.permissions) - allowed.keys():
                raise DomainError('account_permission_scope', '权限超出该部门的操作范围')
            user.permissions = ','.join(dict.fromkeys(payload.permissions))
        if payload.workshop_codes is not None:
            if user.department_code is None or user.position != 'clerk':
                raise DomainError('account_workshop_role', '仅生产文员可分配车间权限')
            codes = set(payload.workshop_codes)
            choices = workshop_choices(session, department_code=user.department_code, codes=codes)
            if {shop['code'] for shop in choices} != codes:
                raise DomainError('account_workshop_scope', '车间必须属于此文员所在部门')
            replace_workshop_codes(session, user, codes)
        if payload.execution_target_codes is not None:
            if user.department_code is None or user.position != 'clerk':
                raise DomainError('account_target_role', '仅生产文员可分配节点权限')
            codes = set(payload.execution_target_codes)
            allowed = {target['code'] for target in execution_target_choices(session) if target['department_code'] == user.department_code}
            if codes - allowed:
                raise DomainError('account_target_scope', '节点必须属于此文员所在部门')
            replace_execution_codes(session, user, codes)
        return change_account(session, user)

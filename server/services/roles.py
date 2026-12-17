"""Granting and revoking roles, with the audit log. Shared by sign-in and user management."""


def grant(uow, user_id, role_name, actor_id=None, reason=None):
    role = uow.roles.by_name(role_name)
    if role is None:
        raise KeyError(role_name)
    if uow.roles.assignment(user_id, role.id):
        return False
    uow.roles.assign(user_id, role.id, actor_id)
    uow.audit.add(user_id, role.id, "grant", actor_id, reason)
    return True


def revoke(uow, user_id, role_name, actor_id=None, reason=None):
    role = uow.roles.by_name(role_name)
    if role is None:
        raise KeyError(role_name)
    a = uow.roles.assignment(user_id, role.id)
    if not a:
        return False
    uow.roles.unassign(a)
    uow.audit.add(user_id, role.id, "revoke", actor_id, reason)
    return True

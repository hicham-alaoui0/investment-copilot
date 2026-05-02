"""
Role-Based Access Control (RBAC).
Defines Roles and Permissions.
"""
from typing import List
from invcopilot.security.context import AuthContext

# --- Permissions ---
PERM_VIEW_DATA = "view_data"
PERM_RUN_TOOLS = "run_tools"
PERM_GENERATE_REPORT = "generate_report"
PERM_CREATE_DRAFT = "create_draft"
PERM_APPROVE_DRAFT = "approve_draft"
PERM_SUBMIT_ORDER = "submit_order"
PERM_ADMIN_PANEL = "admin_panel"
PERM_SYSTEM_CONFIG = "system_config"

# --- Roles ---
ROLE_ADMIN = "admin"
ROLE_USER = "user"

# --- Mapping ---
# Admin has everything
_ADMIN_PERMS = {
    PERM_VIEW_DATA, PERM_RUN_TOOLS, PERM_GENERATE_REPORT, 
    PERM_CREATE_DRAFT, PERM_APPROVE_DRAFT, PERM_SUBMIT_ORDER,
    PERM_ADMIN_PANEL, PERM_SYSTEM_CONFIG
}

# User has restricted access
_USER_PERMS = {
    PERM_VIEW_DATA, PERM_RUN_TOOLS, PERM_GENERATE_REPORT,
    PERM_CREATE_DRAFT 
    # NO approve, NO submit, NO admin
}

def get_permissions(role: str) -> set:
    if role == ROLE_ADMIN:
        return _ADMIN_PERMS
    elif role == ROLE_USER:
        return _USER_PERMS
    return set()

def has_permission(ctx: AuthContext, permission: str) -> bool:
    """Checks if the user context has the required permission."""
    if not ctx:
        return False
    perms = get_permissions(ctx.role)
    return permission in perms

class PermissionError(Exception):
    """Raised when access is denied."""
    pass

def require_permission(ctx: AuthContext, permission: str):
    """Raises PermissionError if missing."""
    if not has_permission(ctx, permission):
        raise PermissionError(f"User '{ctx.username}' ({ctx.role}) lacks permission: {permission}")

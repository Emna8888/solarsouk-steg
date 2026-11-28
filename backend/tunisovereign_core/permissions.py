from rest_framework.permissions import BasePermission

from .models import StakeholderUser

Role = StakeholderUser.Role


class _RolePermission(BasePermission):
    allowed_roles = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


class IsProsumer(_RolePermission):
    allowed_roles = (Role.PROSUMER,)


class IsSTEGAuditor(_RolePermission):
    allowed_roles = (Role.STEG_AUDITOR,)


class IsGridAdmin(_RolePermission):
    allowed_roles = (Role.GRID_ADMIN,)


class IsAgentService(_RolePermission):
    allowed_roles = (Role.AGENT_SERVICE,)

"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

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


from rest_framework.permissions import SAFE_METHODS  # noqa: E402

ALL_ROLES = tuple(Role.values)


def role_policy(read, write):
    """Build a permission class: `read` roles for GET/HEAD/OPTIONS, `write` roles for the rest."""

    class RolePolicy(BasePermission):
        def has_permission(self, request, view):
            user = request.user
            if not (user and user.is_authenticated):
                return False
            allowed = read if request.method in SAFE_METHODS else write
            return user.role in allowed

    return RolePolicy

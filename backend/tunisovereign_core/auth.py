"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.contrib.auth.password_validation import validate_password
from rest_framework import generics, permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import StakeholderUser
from .permissions import IsGridAdmin, IsSTEGAuditor


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])

    class Meta:
        model = StakeholderUser
        fields = ["id", "username", "email", "password", "governorate", "wallet_address", "preferred_dialect"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        # Public sign-up ALWAYS creates a PROSUMER. Other roles are assigned by a GRID_ADMIN.
        return StakeholderUser.objects.create_user(role=StakeholderUser.Role.PROSUMER, **validated_data)


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]


class StakeholderTokenSerializer(TokenObtainPairSerializer):
    """Adds role, governorate, microgrid and wallet_address to the JWT claims (contract C7)."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["governorate"] = user.governorate
        token["microgrid"] = user.microgrid.name if user.microgrid_id else None
        token["wallet_address"] = user.wallet_address or ""
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["role"] = self.user.role
        return data


class LoginView(TokenObtainPairView):
    serializer_class = StakeholderTokenSerializer


class MeView(APIView):
    def get(self, request):
        u = request.user
        return Response({
            "username": u.username, "role": u.role, "governorate": u.governorate,
            "microgrid": u.microgrid.name if u.microgrid_id else None,
        })


class AuditPingView(APIView):
    """Demo endpoint proving role-based access: STEG auditor or grid admin only."""
    permission_classes = [IsSTEGAuditor | IsGridAdmin]

    def get(self, request):
        return Response({"ok": True, "role": request.user.role})

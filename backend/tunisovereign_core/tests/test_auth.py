"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from tunisovereign_core.models import MicroGrid, StakeholderUser

R = StakeholderUser.Role
PW = "Demo12345!"


class AuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        grid = MicroGrid.objects.create(name="Test Grid", governorate="Tozeur",
                                        feeder_capacity_kw=500, daily_export_limit_kwh=3000)
        for role in R.values:
            StakeholderUser.objects.create_user(username=f"u_{role.lower()}", password=PW, role=role, microgrid=grid)

    def login(self, role, password=PW):
        return self.client.post("/api/auth/login/", {"username": f"u_{role.lower()}", "password": password}, format="json")

    def as_role(self, role):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.login(role).data['access']}")

    def test_register_always_creates_prosumer(self):
        r = self.client.post("/api/auth/register/", {"username": "new", "password": "Str0ng-Pass-77", "role": "GRID_ADMIN"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(StakeholderUser.objects.get(username="new").role, R.PROSUMER)

    def test_register_rejects_weak_password(self):
        r = self.client.post("/api/auth/register/", {"username": "weak", "password": "123"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_login_token_contains_role_claims(self):
        for role in R.values:
            token = AccessToken(self.login(role).data["access"])
            self.assertEqual(token["role"], role)
            self.assertEqual(token["microgrid"], "Test Grid")

    def test_login_wrong_password(self):
        self.assertEqual(self.login(R.PROSUMER, "wrong").status_code, 401)

    def test_refresh_returns_new_access_token(self):
        refresh = self.login(R.PROSUMER).data["refresh"]
        r = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)

    def test_me_requires_token(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.as_role(R.PROSUMER)
        r = self.client.get("/api/auth/me/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["role"], R.PROSUMER)

    def test_role_based_access(self):
        expected = {R.PROSUMER: 403, R.AGENT_SERVICE: 403, R.STEG_AUDITOR: 200, R.GRID_ADMIN: 200}
        for role, code in expected.items():
            self.as_role(role)
            self.assertEqual(self.client.get("/api/auth/audit-ping/").status_code, code, role)

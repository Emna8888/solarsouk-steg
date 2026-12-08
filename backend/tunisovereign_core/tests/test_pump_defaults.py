"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from tunisovereign_core.models import EnergyNode, MicroGrid, StakeholderUser

URL = "/api/v1/darja-intent/"


class PumpDefaultsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        grid = MicroGrid.objects.create(name="Tozeur Co-op", governorate="Tozeur",
                                        feeder_capacity_kw=500, daily_export_limit_kwh=3000)
        cls.user = StakeholderUser.objects.create_user(username="pro", password="x", role="PROSUMER", microgrid=grid)
        EnergyNode.objects.create(microgrid=grid, owner=cls.user, node_code="TOZ-PUMP-01", site_type="PUMP", pump_kw=15)

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_pump_kw_comes_from_the_node_and_pump_hours_is_forwarded(self, agent):
        agent.return_value = {"thread_id": "t1"}
        r = self.client.post(URL, {"node_code": "TOZ-PUMP-01", "pump_hours": 3}, format="json")
        self.assertEqual(r.status_code, 200)
        payload = agent.call_args[0][0]
        self.assertEqual(payload["pump_kw"], 15)
        self.assertEqual(payload["pump_hours"], 3)

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_explicit_pump_kw_is_not_overridden_and_hours_are_validated(self, agent):
        agent.return_value = {"thread_id": "t2"}
        self.client.post(URL, {"node_code": "TOZ-PUMP-01", "pump_kw": 9}, format="json")
        self.assertEqual(agent.call_args[0][0]["pump_kw"], 9)
        self.assertEqual(self.client.post(URL, {"text": "hi", "pump_hours": 30}, format="json").status_code, 400)

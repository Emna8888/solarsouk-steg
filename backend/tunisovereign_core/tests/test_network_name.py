from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from tunisovereign_core.models import OnChainZKReceipt, StakeholderUser


class NetworkNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = StakeholderUser.objects.create_user(username="pro", password="x", role="PROSUMER")

    def run_view(self, extra):
        base = {"thread_id": "t-net", "commitment_hash": "0x" + "a" * 64, "tx_hash": "0x" + "b" * 64, "block_number": 1}
        with patch("tunisovereign_core.api_rest.call_agent", return_value={**base, **extra}):
            client = APIClient()
            client.force_authenticate(self.user)
            self.assertEqual(client.post("/api/v1/darja-intent/", {"text": "hi"}, format="json").status_code, 200)
        return OnChainZKReceipt.objects.get().network_name

    def test_explicit_network_name_wins(self):
        self.assertEqual(self.run_view({"network_name": "Foundry-Anvil-Local"}), "Foundry-Anvil-Local")

    def test_mock_flag_is_stored_as_mock(self):
        self.assertEqual(self.run_view({"mock": True}), "MOCK")

    def test_explicit_mock_name(self):
        self.assertEqual(self.run_view({"network_name": "MOCK", "mock": True}), "MOCK")

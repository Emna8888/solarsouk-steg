"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from tunisovereign_core.models import MicroGrid, OnChainZKReceipt, StakeholderUser

R = StakeholderUser.Role


class PrivateWitnessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.grid = MicroGrid.objects.create(name="Tozeur Co-op", governorate="Tozeur",
                                            feeder_capacity_kw=500, daily_export_limit_kwh=3000)
        cls.pro = StakeholderUser.objects.create_user(username="pro", password="x", role=R.PROSUMER, microgrid=cls.grid)
        cls.aud = StakeholderUser.objects.create_user(username="aud", password="x", role=R.STEG_AUDITOR)

    def setUp(self):
        self.client = APIClient()

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_payload_gets_microgrid_limits(self, agent):
        agent.return_value = {"thread_id": "t1"}
        self.client.force_authenticate(self.pro)
        self.client.post("/api/v1/darja-intent/", {"text": "hi"}, format="json")
        payload = agent.call_args[0][0]
        self.assertEqual(payload["daily_export_limit_kwh"], 3000)
        self.assertEqual(payload["feeder_capacity_kw"], 500)
        self.assertEqual(payload["microgrid"], "Tozeur Co-op")

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_salt_and_witness_are_stored_privately_and_never_returned(self, agent):
        agent.return_value = {
            "thread_id": "t2", "commitment_hash": "0x" + "a" * 64, "tx_hash": "0x" + "b" * 64, "block_number": 3,
            "salt": "ab" * 16, "private_witness": {"node_id": "TOZ-PUMP-01", "exact_kwh": 42, "limit_kwh": 3000}}
        self.client.force_authenticate(self.pro)
        r = self.client.post("/api/v1/darja-intent/", {"text": "hi"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("salt", r.data)
        self.assertNotIn("private_witness", r.data)
        receipt = OnChainZKReceipt.objects.get()
        self.assertEqual(receipt.salt_hex, "ab" * 16)
        self.assertEqual(receipt.private_witness_json["exact_kwh"], 42)
        self.client.force_authenticate(self.aud)
        item = self.client.get("/api/v1/zk-receipts/").data["results"][0]
        self.assertNotIn("salt_hex", item)
        self.assertNotIn("private_witness_json", item)

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_mock_receipt_is_not_marked_as_on_chain_verified(self, agent):
        agent.return_value = {
            "thread_id": "mock-thread",
            "commitment_hash": "0x" + "e" * 64,
            "tx_hash": "0x" + "f" * 64,
            "block_number": 12,
            "salt": "cd" * 16,
            "private_witness": {
                "node_id": "TOZ-PUMP-01",
                "exact_kwh": 42,
                "limit_kwh": 3000,
            },
            "mock": True,
        }
        self.client.force_authenticate(self.pro)
        response = self.client.post(
            "/api/v1/darja-intent/",
            {"text": "hi"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        receipt = OnChainZKReceipt.objects.get()
        self.assertEqual(receipt.network_name, "MOCK")
        self.assertFalse(receipt.is_verified_on_chain)

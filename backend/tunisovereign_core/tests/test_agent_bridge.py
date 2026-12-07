"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from tunisovereign_core.agent_bridge import ROOT
from tunisovereign_core.models import AgentLoopExecution, OnChainZKReceipt, StakeholderUser

URL = "/api/v1/darja-intent/"


class AgentBridgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = StakeholderUser.objects.create_user(username="pro", password="x", role=StakeholderUser.Role.PROSUMER)

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_bridge_points_to_repo_root_where_agent_lives(self):
        self.assertTrue((ROOT / "agent").is_dir())

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_refused_plan_saves_execution_without_receipt(self, mock_agent):
        mock_agent.return_value = {
            "thread_id": "t-refused", "anomaly_status": "CRITICAL", "commitment_hash": None, "tx_hash": None,
            "block_number": None, "mcp_decision": {"within_limit": False}, "parsed_intent": None,
            "final_recommendation": "Plan refused: feeder would exceed 92%", "confidence": 0.0,
            "trace": [{"node": "policy_gate", "output": "refused"}]}
        r = self.client.post(URL, {"text": "Nheb nechghel el pompa"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(AgentLoopExecution.objects.count(), 1)
        self.assertEqual(OnChainZKReceipt.objects.count(), 0)

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_successful_plan_saves_receipt(self, mock_agent):
        mock_agent.return_value = {
            "thread_id": "t-ok", "commitment_hash": "0x" + "a" * 64, "tx_hash": "0x" + "b" * 64,
            "block_number": 5, "mcp_decision": {"within_limit": True}, "confidence": 0.9}
        r = self.client.post(URL, {"text": "hi"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(OnChainZKReceipt.objects.get().block_number, 5)

    @patch("tunisovereign_core.api_rest.call_agent")
    def test_optional_metrics_are_forwarded_to_the_agent(self, mock_agent):
        mock_agent.return_value = {"thread_id": "t-metrics"}
        body = {"text": "hi", "feeder_load_pct": 97.5, "pump_kw": 12, "forecast_gen_kw": 40}
        self.assertEqual(self.client.post(URL, body, format="json").status_code, 200)
        payload = mock_agent.call_args[0][0]
        self.assertEqual((payload["feeder_load_pct"], payload["pump_kw"], payload["forecast_gen_kw"]), (97.5, 12.0, 40.0))
        self.assertEqual(self.client.post(URL, {"text": "hi", "feeder_load_pct": 999}, format="json").status_code, 400)

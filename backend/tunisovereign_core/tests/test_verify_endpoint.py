"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import sys
import types
from unittest.mock import Mock, patch

from django.test import TestCase
from rest_framework.test import APIClient

from tunisovereign_core.models import AgentLoopExecution, OnChainZKReceipt, StakeholderUser

R = StakeholderUser.Role
WITNESS = {"node_id": "TOZ-PUMP-01", "exact_kwh": 42, "limit_kwh": 3000}


class VerifyEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {r: StakeholderUser.objects.create_user(username=f"u_{r.lower()}", password="x", role=r) for r in R.values}
        ex = AgentLoopExecution.objects.create(thread_id="t1", trigger_source="gRPC_Anomaly", final_recommendation="x", confidence_score=0.9)
        cls.receipt = OnChainZKReceipt.objects.create(
            agent_execution=ex, zk_commitment_hash="0x" + "a" * 64, tx_hash="0x" + "b" * 64, block_number=1,
            salt_hex="ab" * 16, private_witness_json=WITNESS)
        ex2 = AgentLoopExecution.objects.create(thread_id="t2", trigger_source="gRPC_Anomaly", final_recommendation="x", confidence_score=0.9)
        cls.no_witness = OnChainZKReceipt.objects.create(
            agent_execution=ex2, zk_commitment_hash="0x" + "c" * 64, tx_hash="0x" + "d" * 64, block_number=2)

    def setUp(self):
        self.client = APIClient()
        self.verifier = Mock(return_value=True)
        fake = types.SimpleNamespace(verify_commitment=self.verifier)
        p = patch.dict(sys.modules, {"contracts": types.ModuleType("contracts"), "contracts.web3_zk_client": fake})
        p.start()
        self.addCleanup(p.stop)

    def url(self, receipt):
        return f"/api/v1/zk-receipts/{receipt.id}/verify/"

    def test_auditor_gets_verified_and_nothing_private_is_returned(self):
        self.client.force_authenticate(self.users[R.STEG_AUDITOR])
        r = self.client.post(self.url(self.receipt))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["verified"])
        self.assertNotIn("salt", str(r.data).lower())
        self.assertNotIn("exact_kwh", str(r.data))
        args = self.verifier.call_args[0]
        self.assertEqual(args[0], WITNESS)                  # witness passed unchanged
        self.assertEqual(args[1], "ab" * 16)  # salt as hexadecimal text
        self.assertEqual(args[2], "0x" + "a" * 64)

    def test_only_auditor_and_admin_can_verify(self):
        for role, code in {R.PROSUMER: 403, R.AGENT_SERVICE: 403, R.STEG_AUDITOR: 200, R.GRID_ADMIN: 200}.items():
            self.client.force_authenticate(self.users[role])
            self.assertEqual(self.client.post(self.url(self.receipt)).status_code, code, role)

    def test_receipt_without_private_witness_returns_409(self):
        self.client.force_authenticate(self.users[R.GRID_ADMIN])
        self.assertEqual(self.client.post(self.url(self.no_witness)).status_code, 409)

    def test_failing_verifier_returns_verified_false(self):
        self.verifier.side_effect = ValueError("bad witness")
        self.client.force_authenticate(self.users[R.GRID_ADMIN])
        r = self.client.post(self.url(self.receipt))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["verified"])

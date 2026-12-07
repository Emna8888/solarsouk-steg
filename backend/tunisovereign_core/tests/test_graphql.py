"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import json
import uuid

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework_simplejwt.tokens import AccessToken

from tunisovereign_core.models import (AgentLoopExecution, AnomalyAndForecastEvent, EnergyNode, MicroGrid,
                                       OnChainZKReceipt, StakeholderUser)

R = StakeholderUser.Role
QUERY = """
{ microgrids { name nodes { nodeCode latestAnomalies(limit: 3) {
    severity anomalyType agentExecution { threadId traceJson receipt { txHash blockNumber } } } } } }
"""


def build(tag, grids, nodes, anomalies, owner=None):
    """Create `grids` micro-grids, each with `nodes` nodes, each with `anomalies` anomalies + agent run + receipt."""
    created = []
    for g in range(grids):
        grid = MicroGrid.objects.create(name=f"{tag}-grid-{g}", governorate="Tozeur",
                                        feeder_capacity_kw=500, daily_export_limit_kwh=3000)
        created.append(grid)
        for n in range(nodes):
            node = EnergyNode.objects.create(microgrid=grid, owner=owner if n == 0 else None,
                                             node_code=f"{tag}-{g}-{n}", site_type="FARM", panel_kwp=10)
            for a in range(anomalies):
                ex = AgentLoopExecution.objects.create(thread_id=f"{tag}-{g}-{n}-{a}", trigger_source="gRPC_Anomaly",
                                                       final_recommendation="x", confidence_score=0.9,
                                                       trace_json=[{"node": "intake"}])
                OnChainZKReceipt.objects.create(agent_execution=ex, zk_commitment_hash="0x" + uuid.uuid4().hex * 2,
                                                tx_hash="0x" + uuid.uuid4().hex * 2, block_number=a)
                AnomalyAndForecastEvent.objects.create(node=node, anomaly_type="FEEDER_OVERLOAD", severity="CRITICAL",
                                                       isolation_forest_score=-0.4, agent_execution=ex)
    return created


class GraphQLTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.auditor = StakeholderUser.objects.create_user(username="aud", password="x", role=R.STEG_AUDITOR)

    def gql(self, user, query=QUERY):
        headers = {}
        if user:
            headers["HTTP_AUTHORIZATION"] = f"Bearer {AccessToken.for_user(user)}"
        return self.client.post("/graphql/", data=json.dumps({"query": query}),
                                content_type="application/json", **headers)

    def test_requires_authentication(self):
        body = self.gql(None).json()
        self.assertIn("errors", body)
        self.assertIsNone(body.get("data"))

    def test_nested_chain_microgrid_to_receipt(self):
        build("a", grids=1, nodes=1, anomalies=2)
        body = self.gql(self.auditor).json()
        self.assertNotIn("errors", body)
        node = body["data"]["microgrids"][0]["nodes"][0]
        self.assertEqual(len(node["latestAnomalies"]), 2)
        first = node["latestAnomalies"][0]
        self.assertEqual(first["severity"], "CRITICAL")
        self.assertTrue(first["agentExecution"]["receipt"]["txHash"].startswith("0x"))

    def test_latest_limit_is_respected(self):
        build("a", grids=1, nodes=1, anomalies=5)
        body = self.gql(self.auditor).json()
        self.assertEqual(len(body["data"]["microgrids"][0]["nodes"][0]["latestAnomalies"]), 3)

    def test_query_count_is_constant_no_n_plus_one(self):
        build("small", grids=2, nodes=2, anomalies=3)
        with CaptureQueriesContext(connection) as small:
            r1 = self.gql(self.auditor).json()
        build("big", grids=3, nodes=4, anomalies=5)  # 5 grids, 16 nodes, 60 anomalies in total
        with CaptureQueriesContext(connection) as big:
            r2 = self.gql(self.auditor).json()
        self.assertEqual(len(r1["data"]["microgrids"]), 2)
        self.assertEqual(len(r2["data"]["microgrids"]), 5)
        self.assertEqual(len(small), len(big), "SQL query count must not grow with the data (N+1)")
        self.assertLessEqual(len(big), 8)

    def test_prosumer_sees_only_own_nodes_and_no_receipts(self):
        prosumer = StakeholderUser.objects.create_user(username="pro", password="x", role=R.PROSUMER)
        grids = build("p", grids=1, nodes=2, anomalies=2, owner=prosumer)
        prosumer.microgrid = grids[0]
        prosumer.save()
        body = self.gql(prosumer).json()
        self.assertNotIn("errors", body)
        self.assertEqual(len(body["data"]["microgrids"]), 1)
        nodes = body["data"]["microgrids"][0]["nodes"]
        self.assertEqual(len(nodes), 1)  # only the node she owns
        for anomaly in nodes[0]["latestAnomalies"]:
            self.assertIsNone(anomaly["agentExecution"])  # audit data is hidden from prosumers

    def test_zk_receipt_lookup_is_for_auditors(self):
        build("r", grids=1, nodes=1, anomalies=1)
        tx = OnChainZKReceipt.objects.first().tx_hash
        q = '{ zkReceipt(txHash: "%s") { blockNumber isVerifiedOnChain } }' % tx
        self.assertEqual(self.gql(self.auditor, q).json()["data"]["zkReceipt"]["blockNumber"], 0)
        prosumer = StakeholderUser.objects.create_user(username="pro2", password="x", role=R.PROSUMER)
        self.assertIn("errors", self.gql(prosumer, q).json())

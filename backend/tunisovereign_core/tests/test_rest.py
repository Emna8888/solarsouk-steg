"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from tunisovereign_core.models import AgentLoopExecution, EnergyNode, MicroGrid, StakeholderUser, TelemetryReading

R = StakeholderUser.Role
API = "/api/v1"


class RestApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.grid = MicroGrid.objects.create(name="Tozeur Co-op", governorate="Tozeur", feeder_capacity_kw=500, daily_export_limit_kwh=3000)
        cls.other = MicroGrid.objects.create(name="Kebili Co-op", governorate="Kebili", feeder_capacity_kw=450, daily_export_limit_kwh=2700)
        cls.users = {r: StakeholderUser.objects.create_user(username=f"u_{r.lower()}", password="x", role=r, microgrid=cls.grid) for r in R.values}
        owner = cls.users[R.PROSUMER]
        cls.farm = EnergyNode.objects.create(microgrid=cls.grid, owner=owner, node_code="TOZ-FARM-01", site_type="FARM", panel_kwp=50)
        cls.pump = EnergyNode.objects.create(microgrid=cls.grid, owner=owner, node_code="TOZ-PUMP-01", site_type="PUMP", pump_kw=15)
        cls.foreign = EnergyNode.objects.create(microgrid=cls.other, node_code="KEB-FARM-01", site_type="FARM", panel_kwp=40)

    def setUp(self):
        self.client = APIClient()

    def as_role(self, role):
        self.client.force_authenticate(self.users[role])

    def post(self, url, data):
        return self.client.post(f"{API}/{url}/", data, format="json")

    def ts(self):
        return timezone.now().isoformat()

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(f"{API}/microgrids/").status_code, 401)

    def test_prosumer_sees_only_own_data(self):
        self.as_role(R.PROSUMER)
        codes = {n["node_code"] for n in self.client.get(f"{API}/nodes/").data["results"]}
        self.assertEqual(codes, {"TOZ-FARM-01", "TOZ-PUMP-01"})
        self.assertEqual(self.client.get(f"{API}/microgrids/").data["count"], 1)
        self.as_role(R.GRID_ADMIN)
        self.assertEqual(self.client.get(f"{API}/nodes/").data["count"], 3)

    def test_microgrid_write_rules(self):
        body = {"name": "Tataouine Co-op", "governorate": "Tataouine", "feeder_capacity_kw": 400, "daily_export_limit_kwh": 2400}
        self.as_role(R.PROSUMER)
        self.assertEqual(self.post("microgrids", body).status_code, 403)
        self.as_role(R.GRID_ADMIN)
        self.assertEqual(self.post("microgrids", body).status_code, 201)
        self.assertEqual(self.post("microgrids", {**body, "name": "Bad", "feeder_capacity_kw": -5}).status_code, 400)

    def test_node_validation(self):
        self.as_role(R.GRID_ADMIN)
        base = {"microgrid": str(self.grid.id), "site_type": "SME", "panel_kwp": 30, "battery_kwh": 20, "pump_kw": 0}
        self.assertEqual(self.post("nodes", {**base, "node_code": "ABC"}).status_code, 400)
        self.assertEqual(self.post("nodes", {**base, "node_code": "TOZ-SME-01"}).status_code, 201)
        self.assertEqual(self.post("nodes", {**base, "node_code": "TOZ-PUMP-02", "site_type": "PUMP"}).status_code, 400)

    def test_telemetry_validation_and_bulk(self):
        self.as_role(R.AGENT_SERVICE)
        ok = {"node_code": "TOZ-FARM-01", "timestamp": self.ts(), "metric_type": "VOLTAGE", "value": 221.5}
        r = self.post("telemetry", ok)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["ingestion_protocol"], "REST")
        self.assertEqual(self.post("telemetry", {**ok, "metric_type": "BATT_SOC", "value": 150}).status_code, 400)
        bulk = [{**ok, "metric_type": "GEN_KW", "value": 12}, {**ok, "metric_type": "BATT_SOC", "value": 80}, {**ok, "value": 219}]
        self.assertEqual(self.post("telemetry", bulk).status_code, 201)
        self.assertEqual(TelemetryReading.objects.count(), 4)

    def test_telemetry_filtering(self):
        now = timezone.now()
        TelemetryReading.objects.create(node=self.farm, timestamp=now, metric_type="VOLTAGE", value=220)
        TelemetryReading.objects.create(node=self.farm, timestamp=now, metric_type="GEN_KW", value=30)
        self.as_role(R.STEG_AUDITOR)
        self.assertEqual(self.client.get(f"{API}/telemetry/?metric_type=VOLTAGE").data["count"], 1)
        self.assertEqual(self.client.get(f"{API}/telemetry/?node__node_code=KEB-FARM-01").data["count"], 0)

    def test_prosumer_writes_only_own_nodes(self):
        self.as_role(R.PROSUMER)
        body = {"node_code": "KEB-FARM-01", "timestamp": self.ts(), "metric_type": "VOLTAGE", "value": 220}
        self.assertEqual(self.post("telemetry", body).status_code, 403)
        self.assertEqual(self.post("telemetry", {**body, "node_code": "TOZ-FARM-01"}).status_code, 201)

    def test_pump_schedule_rules(self):
        self.as_role(R.PROSUMER)
        base = {"node_code": "TOZ-PUMP-01", "start_time": "11:00:00", "end_time": "13:00:00", "pump_kw": 10}
        self.assertEqual(self.post("pump-schedules", {**base, "start_time": "14:00:00"}).status_code, 400)
        self.assertEqual(self.post("pump-schedules", {**base, "node_code": "TOZ-FARM-01"}).status_code, 400)
        self.assertEqual(self.post("pump-schedules", {**base, "pump_kw": 99}).status_code, 400)
        self.assertEqual(self.post("pump-schedules", base).status_code, 201)

    def test_settlement_net_amount(self):
        self.as_role(R.PROSUMER)
        body = {"node_code": "TOZ-FARM-01", "period_start": "2026-11-01", "period_end": "2026-11-30",
                "kwh_exported": 100, "kwh_imported": 40, "tariff_millimes_per_kwh": 200}
        r = self.post("settlements", body)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Decimal(r.data["net_amount_tnd"]), Decimal("12.000"))
        self.assertEqual(self.post("settlements", {**body, "period_end": "2026-10-01"}).status_code, 400)

    def test_auditor_is_read_only_and_agent_can_write(self):
        body = {"node_code": "TOZ-FARM-01", "anomaly_type": "FEEDER_OVERLOAD", "severity": "CRITICAL", "isolation_forest_score": -0.42}
        self.as_role(R.STEG_AUDITOR)
        self.assertEqual(self.client.get(f"{API}/anomalies/").status_code, 200)
        self.assertEqual(self.post("anomalies", body).status_code, 403)
        self.as_role(R.AGENT_SERVICE)
        self.assertEqual(self.post("anomalies", body).status_code, 201)

    def test_receipts_validation_privacy_and_immutability(self):
        ex = AgentLoopExecution.objects.create(thread_id="t1", trigger_source="gRPC_Anomaly", final_recommendation="x", confidence_score=0.9)
        good = {"agent_execution": ex.id, "zk_commitment_hash": "0x" + "a" * 64, "tx_hash": "0x" + "b" * 64,
                "block_number": 7, "public_inputs_json": {"kwh_settled": 120, "limit": 3000}}
        self.as_role(R.AGENT_SERVICE)
        self.assertEqual(self.post("zk-receipts", {**good, "tx_hash": "0x123"}).status_code, 400)
        self.assertEqual(self.post("zk-receipts", {**good, "public_inputs_json": {"gps": "33.9,8.1"}}).status_code, 400)
        r = self.post("zk-receipts", good)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.patch(f"{API}/zk-receipts/{r.data['id']}/", {"block_number": 8}, format="json").status_code, 405)
        self.as_role(R.PROSUMER)
        self.assertEqual(self.client.get(f"{API}/zk-receipts/").status_code, 403)

    def test_darja_intent(self):
        self.as_role(R.PROSUMER)
        self.assertEqual(self.post("darja-intent", {}).status_code, 400)
        r = self.post("darja-intent", {"text": "Nheb nechghel el pompa el 3chiya, behi walla le?"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("thread_id", r.data)
        self.assertEqual(AgentLoopExecution.objects.count(), 1)
        self.as_role(R.STEG_AUDITOR)
        self.assertEqual(self.post("darja-intent", {"text": "hello"}).status_code, 403)

    def test_external_irradiance(self):
        self.as_role(R.AGENT_SERVICE)
        r = self.post("external-irradiance", {"microgrid": "Tozeur", "irradiance_wm2": 850})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["readings_created"], 1)
        self.assertEqual(self.post("external-irradiance", {"microgrid": "Atlantis", "irradiance_wm2": 850}).status_code, 400)
        self.as_role(R.PROSUMER)
        self.assertEqual(self.post("external-irradiance", {"microgrid": "Tozeur", "irradiance_wm2": 850}).status_code, 403)

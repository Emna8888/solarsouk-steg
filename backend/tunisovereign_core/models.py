"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q


class StakeholderUser(AbstractUser):
    class Role(models.TextChoices):
        PROSUMER = "PROSUMER", "Prosumer (farm / SME / pump owner)"
        STEG_AUDITOR = "STEG_AUDITOR", "STEG / Regional Energy Auditor"
        GRID_ADMIN = "GRID_ADMIN", "National Grid / Ministry Admin"
        AGENT_SERVICE = "AGENT_SERVICE", "Autonomous AI Agent & MCP Service Account"

    role = models.CharField(max_length=24, choices=Role.choices, default=Role.PROSUMER)
    governorate = models.CharField(max_length=64, db_index=True, default="Tozeur")
    microgrid = models.ForeignKey("MicroGrid", null=True, blank=True, on_delete=models.SET_NULL, related_name="members")
    wallet_address = models.CharField(max_length=42, blank=True, null=True)
    preferred_dialect = models.CharField(max_length=16, default="ar-TN")


class MicroGrid(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    governorate = models.CharField(max_length=64, db_index=True)
    feeder_capacity_kw = models.FloatField(help_text="Capacity of the shared feeder line (kW)")
    daily_export_limit_kwh = models.FloatField(help_text="Max kWh the micro-grid may settle per day")
    contract_address = models.CharField(max_length=42, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.governorate})"


class EnergyNode(models.Model):
    class SiteType(models.TextChoices):
        FARM = "FARM", "Agrivoltaic farm"
        SME = "SME", "SME rooftop solar"
        PUMP = "PUMP", "Irrigation pump station"

    microgrid = models.ForeignKey(MicroGrid, on_delete=models.CASCADE, related_name="nodes")
    owner = models.ForeignKey(StakeholderUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="owned_nodes")
    node_code = models.CharField(max_length=32, unique=True, help_text="e.g. TOZ-FARM-01")
    site_type = models.CharField(max_length=16, choices=SiteType.choices)
    panel_kwp = models.FloatField(default=0.0)
    battery_kwh = models.FloatField(default=0.0)
    pump_kw = models.FloatField(default=0.0)
    is_pump_active = models.BooleanField(default=False)

    def __str__(self):
        return self.node_code


class TelemetryReading(models.Model):
    class MetricType(models.TextChoices):
        GEN_KW = "GEN_KW", "Solar generation (kW)"
        BATT_SOC = "BATT_SOC", "Battery state of charge (%)"
        PUMP_KW = "PUMP_KW", "Irrigation pump load (kW)"
        VOLTAGE = "VOLTAGE", "Inverter voltage (V)"
        FEEDER_LOAD_PCT = "FEEDER_LOAD_PCT", "Feeder load (% of capacity)"
        IRRADIANCE = "IRRADIANCE", "Solar irradiance (W/m2)"

    node = models.ForeignKey(EnergyNode, on_delete=models.CASCADE, related_name="readings")
    timestamp = models.DateTimeField(db_index=True)
    metric_type = models.CharField(max_length=16, choices=MetricType.choices)
    value = models.FloatField()
    ingestion_protocol = models.CharField(max_length=16, default="gRPC")  # gRPC, REST, GraphQL

    class Meta:
        indexes = [models.Index(fields=["node", "metric_type", "-timestamp"])]


class AnomalyAndForecastEvent(models.Model):
    class Severity(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        CRITICAL = "CRITICAL", "Critical"

    class AnomalyType(models.TextChoices):
        FEEDER_OVERLOAD = "FEEDER_OVERLOAD", "Feeder overload"
        VOLTAGE_DEVIATION = "VOLTAGE_DEVIATION", "Voltage outside 220 V +/- 6%"
        OFFPEAK_PUMPING = "OFFPEAK_PUMPING", "Pumping outside the solar window"
        GENERATION_DROP = "GENERATION_DROP", "Inverter generation drop"

    node = models.ForeignKey(EnergyNode, on_delete=models.CASCADE, related_name="anomalies")
    detected_at = models.DateTimeField(auto_now_add=True)
    anomaly_type = models.CharField(max_length=32, choices=AnomalyType.choices)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    isolation_forest_score = models.FloatField()
    forecasted_deficit_24h = models.FloatField(default=0.0, help_text="Forecast peak-load excess (kW) in the next 24 h")
    agent_execution = models.ForeignKey("AgentLoopExecution", null=True, blank=True, on_delete=models.SET_NULL, related_name="anomalies")

    class Meta:
        indexes = [models.Index(fields=["node", "-detected_at"]), models.Index(fields=["severity"])]


class AgentLoopExecution(models.Model):
    thread_id = models.CharField(max_length=64, db_index=True)
    trigger_source = models.CharField(max_length=64)  # Darja_Voice, gRPC_Anomaly, Scheduled_Audit
    darja_transcript = models.TextField(blank=True, help_text="Must not contain personal data")
    parsed_intent_json = models.JSONField(default=dict)
    mcp_tools_invoked = models.JSONField(default=list)
    skills_executed = models.JSONField(default=list)
    trace_json = models.JSONField(default=list, help_text="Node-by-node trace for the dashboard")
    final_recommendation = models.TextField()
    confidence_score = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)


class OnChainZKReceipt(models.Model):
    agent_execution = models.OneToOneField(AgentLoopExecution, on_delete=models.CASCADE, related_name="zk_receipt")
    zk_commitment_hash = models.CharField(max_length=66, unique=True)
    public_inputs_json = models.JSONField(default=dict)
    tx_hash = models.CharField(max_length=66, unique=True)
    block_number = models.PositiveIntegerField()
    network_name = models.CharField(max_length=32, default="Foundry-Anvil-Local")
    is_verified_on_chain = models.BooleanField(default=False)
    # PRIVATE (decision D5): never exposed by REST or GraphQL
    salt_hex = models.CharField(max_length=128, blank=True, default="", editable=False)
    private_witness_json = models.JSONField(default=dict, blank=True, editable=False)


class PumpSchedule(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        APPROVED = "APPROVED", "Approved"
        ANCHORED = "ANCHORED", "Anchored on-chain"
        REJECTED = "REJECTED", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    node = models.ForeignKey(EnergyNode, on_delete=models.CASCADE, related_name="pump_schedules")
    start_time = models.TimeField()
    end_time = models.TimeField()
    pump_kw = models.FloatField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED)
    agent_execution = models.ForeignKey(AgentLoopExecution, null=True, blank=True, on_delete=models.SET_NULL, related_name="pump_schedules")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["node", "status"])]
        constraints = [models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="pump_end_after_start")]


class NetMeterSettlement(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SETTLED = "SETTLED", "Settled on-chain"
        DISPUTED = "DISPUTED", "Disputed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    node = models.ForeignKey(EnergyNode, on_delete=models.CASCADE, related_name="settlements")
    period_start = models.DateField()
    period_end = models.DateField()
    kwh_exported = models.FloatField()
    kwh_imported = models.FloatField()
    tariff_millimes_per_kwh = models.PositiveIntegerField(help_text="Tariff in millimes per kWh")
    net_amount_tnd = models.DecimalField(max_digits=10, decimal_places=3)
    carbon_credits_kg = models.FloatField(default=0.0, help_text="Avoided CO2 in kg")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    agent_execution = models.ForeignKey(AgentLoopExecution, null=True, blank=True, on_delete=models.SET_NULL, related_name="settlements")

    class Meta:
        indexes = [models.Index(fields=["node", "-period_end"])]
        constraints = [
            models.CheckConstraint(condition=Q(kwh_exported__gte=0, kwh_imported__gte=0), name="kwh_non_negative"),
            models.CheckConstraint(condition=Q(period_end__gte=F("period_start")), name="period_end_not_before_start"),
        ]

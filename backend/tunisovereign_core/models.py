import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q


class StakeholderUser(AbstractUser):
    class Role(models.TextChoices):
        HOSPITAL_STAFF = "HOSPITAL_STAFF", "Hospital Staff (ER nurse / doctor / pharmacist)"
        CNAM_AUDITOR = "CNAM_AUDITOR", "CNAM / Regional Health Auditor"
        MINISTRY_ADMIN = "MINISTRY_ADMIN", "Ministry of Health / National Admin"
        AGENT_SERVICE = "AGENT_SERVICE", "Autonomous AI Agent & MCP Service Account"

    role = models.CharField(max_length=24, choices=Role.choices, default=Role.HOSPITAL_STAFF)
    governorate = models.CharField(max_length=64, db_index=True, default="Tunis")
    hospital = models.ForeignKey("Hospital", null=True, blank=True, on_delete=models.SET_NULL, related_name="staff")
    wallet_address = models.CharField(max_length=42, blank=True, null=True)
    preferred_dialect = models.CharField(max_length=16, default="ar-TN")


class Hospital(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    governorate = models.CharField(max_length=64, db_index=True)
    bed_capacity = models.PositiveIntegerField(default=100)
    cnam_monthly_quota = models.FloatField(help_text="Max CNAM-covered units (claims / doses) per month")
    contract_address = models.CharField(max_length=42, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.governorate})"


class Ward(models.Model):
    class WardType(models.TextChoices):
        ER = "ER", "Emergency Room"
        ICU = "ICU", "Intensive Care"
        PEDIATRICS = "PEDIATRICS", "Pediatrics"
        CARDIOLOGY = "CARDIOLOGY", "Cardiology"
        PHARMACY = "PHARMACY", "Pharmacy / Medicine Stock"

    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="wards")
    head = models.ForeignKey(StakeholderUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="headed_wards")
    node_code = models.CharField(max_length=32, unique=True, help_text="e.g. KAS-ER-01")
    ward_type = models.CharField(max_length=16, choices=WardType.choices)
    bed_capacity = models.PositiveIntegerField(default=20)
    is_dispatch_active = models.BooleanField(default=False)

    def __str__(self):
        return self.node_code


class TelemetryReading(models.Model):
    class MetricType(models.TextChoices):
        ER_ARRIVALS = "ER_ARRIVALS", "ER arrivals per hour"
        BED_OCC = "BED_OCC", "Bed occupancy (%)"
        WAIT_MIN = "WAIT_MIN", "Average waiting time (min)"
        DRUG_STOCK = "DRUG_STOCK", "Medicine stock runway (days)"
        CLAIMS_RATE = "CLAIMS_RATE", "CNAM claims per hour"

    node = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="readings")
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
        SURGE = "SURGE", "Epidemic / demand surge"
        DUPLICATE_CLAIM = "DUPLICATE_CLAIM", "Duplicate CNAM claim"
        STOCK_RUNWAY = "STOCK_RUNWAY", "Medicine stock runway too short"
        BED_SATURATION = "BED_SATURATION", "Bed saturation"

    node = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="anomalies")
    detected_at = models.DateTimeField(auto_now_add=True)
    anomaly_type = models.CharField(max_length=32, choices=AnomalyType.choices)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    isolation_forest_score = models.FloatField()
    forecasted_deficit_24h = models.FloatField(default=0.0)

    class Meta:
        indexes = [models.Index(fields=["node", "-detected_at"]), models.Index(fields=["severity"])]


class AgentLoopExecution(models.Model):
    thread_id = models.CharField(max_length=64, db_index=True)
    trigger_source = models.CharField(max_length=64)  # Darja_Voice, gRPC_Anomaly, Scheduled_Audit
    darja_transcript = models.TextField(blank=True, help_text="Must not contain patient names or diagnoses")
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
    is_verified_on_chain = models.BooleanField(default=True)


class TriageCase(models.Model):
    class Level(models.IntegerChoices):
        RESUSCITATION = 1, "1 - Resuscitation"
        EMERGENT = 2, "2 - Emergent"
        URGENT = 3, "3 - Urgent"
        LESS_URGENT = 4, "4 - Less urgent"
        NON_URGENT = 5, "5 - Non-urgent"

    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        IN_CARE = "IN_CARE", "In care"
        TRANSFERRED = "TRANSFERRED", "Transferred"
        DISCHARGED = "DISCHARGED", "Discharged"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ward = models.ForeignKey(Ward, on_delete=models.CASCADE, related_name="triage_cases")
    patient_hash = models.CharField(max_length=64, db_index=True, help_text="Salted hash only, never a real identifier")
    triage_level = models.PositiveSmallIntegerField(choices=Level.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    arrived_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["ward", "status", "triage_level"])]
        constraints = [models.CheckConstraint(condition=Q(triage_level__gte=1, triage_level__lte=5), name="triage_level_1_to_5")]


class CNAMClaim(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        FLAGGED_DUPLICATE = "FLAGGED_DUPLICATE", "Flagged as duplicate"
        REJECTED = "REJECTED", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="claims")
    claim_ref = models.CharField(max_length=40, unique=True)
    patient_hash = models.CharField(max_length=64, db_index=True)
    item_code = models.CharField(max_length=32, help_text="Drug or medical act code, e.g. INSULIN")
    amount_tnd = models.DecimalField(max_digits=10, decimal_places=3)
    claim_date = models.DateField()
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.SUBMITTED)

    class Meta:
        indexes = [models.Index(fields=["patient_hash", "item_code", "claim_date"])]
        constraints = [models.CheckConstraint(condition=Q(amount_tnd__gte=0), name="claim_amount_non_negative")]


class TransferOrder(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        APPROVED = "APPROVED", "Approved"
        ANCHORED = "ANCHORED", "Anchored on-chain"
        REJECTED = "REJECTED", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="outgoing_transfers")
    to_hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="incoming_transfers")
    item_code = models.CharField(max_length=32)
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED)
    agent_execution = models.ForeignKey(AgentLoopExecution, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(from_hospital=F("to_hospital")), name="transfer_different_hospitals")]

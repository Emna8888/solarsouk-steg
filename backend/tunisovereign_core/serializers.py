"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import re
from decimal import ROUND_HALF_UP, Decimal

from rest_framework import serializers

from .models import (AgentLoopExecution, AnomalyAndForecastEvent, EnergyNode, MicroGrid,
                     NetMeterSettlement, OnChainZKReceipt, PumpSchedule, TelemetryReading)

NODE_CODE_RE = re.compile(r"^[A-Z]{3}-(FARM|SME|PUMP)-\d{2}$")
HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
METRIC_RANGES = {
    "GEN_KW": (0, 10000), "BATT_SOC": (0, 100), "PUMP_KW": (0, 1000),
    "VOLTAGE": (0, 500), "FEEDER_LOAD_PCT": (0, 300), "IRRADIANCE": (0, 1500),
}
# Decision D5: private data must never appear in on-chain public inputs.
PRIVATE_KEYS = {"owner", "gps", "latitude", "longitude", "meter_reading", "exact_kwh", "farm_id", "node_id", "identity"}


def node_field():
    """API clients use the node_code (same key as the gRPC proto), not the database id."""
    return serializers.SlugRelatedField(source="node", slug_field="node_code", queryset=EnergyNode.objects.all())


class MicroGridSerializer(serializers.ModelSerializer):
    class Meta:
        model = MicroGrid
        fields = "__all__"

    def validate_feeder_capacity_kw(self, v):
        if v <= 0:
            raise serializers.ValidationError("Must be greater than 0.")
        return v

    def validate_daily_export_limit_kwh(self, v):
        if v <= 0:
            raise serializers.ValidationError("Must be greater than 0.")
        return v

    def validate_contract_address(self, v):
        if v and not ADDRESS_RE.match(v):
            raise serializers.ValidationError("Must be a 0x-prefixed 40-hex-character address.")
        return v


class EnergyNodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EnergyNode
        fields = "__all__"

    def validate_node_code(self, v):
        if not NODE_CODE_RE.match(v):
            raise serializers.ValidationError("Format: <GOV3>-<FARM|SME|PUMP>-<NN>, e.g. TOZ-FARM-01.")
        return v

    def validate(self, a):
        for f in ("panel_kwp", "battery_kwh", "pump_kw"):
            if a.get(f, 0) < 0:
                raise serializers.ValidationError({f: "Must be >= 0."})
        site = a.get("site_type", getattr(self.instance, "site_type", None))
        kw = a.get("pump_kw", getattr(self.instance, "pump_kw", 0.0))
        if site == EnergyNode.SiteType.PUMP and kw <= 0:
            raise serializers.ValidationError({"pump_kw": "A PUMP site needs pump_kw > 0."})
        return a


class TelemetryReadingSerializer(serializers.ModelSerializer):
    node_code = node_field()

    class Meta:
        model = TelemetryReading
        exclude = ["node"]

    def validate(self, a):
        lo, hi = METRIC_RANGES[a["metric_type"]]
        if not lo <= a["value"] <= hi:
            raise serializers.ValidationError({"value": f"{a['metric_type']} must be between {lo} and {hi}."})
        return a


class AnomalyAndForecastEventSerializer(serializers.ModelSerializer):
    node_code = node_field()

    class Meta:
        model = AnomalyAndForecastEvent
        exclude = ["node"]


class PumpScheduleSerializer(serializers.ModelSerializer):
    node_code = node_field()

    class Meta:
        model = PumpSchedule
        exclude = ["node"]

    def validate(self, a):
        inst = self.instance
        g = lambda k: a.get(k, getattr(inst, k, None))  # noqa: E731
        if g("start_time") and g("end_time") and g("end_time") <= g("start_time"):
            raise serializers.ValidationError({"end_time": "end_time must be after start_time."})
        kw = g("pump_kw")
        if kw is not None and kw <= 0:
            raise serializers.ValidationError({"pump_kw": "Must be greater than 0."})
        node = g("node")
        if node is not None:
            if node.pump_kw <= 0:
                raise serializers.ValidationError({"node_code": "This node has no pump."})
            if kw is not None and kw > node.pump_kw:
                raise serializers.ValidationError({"pump_kw": f"Exceeds installed pump power ({node.pump_kw} kW)."})
        return a


class NetMeterSettlementSerializer(serializers.ModelSerializer):
    node_code = node_field()

    class Meta:
        model = NetMeterSettlement
        exclude = ["node"]
        read_only_fields = ["net_amount_tnd"]

    def validate(self, a):
        inst = self.instance
        g = lambda k: a.get(k, getattr(inst, k, None))  # noqa: E731
        if g("period_end") < g("period_start"):
            raise serializers.ValidationError({"period_end": "period_end cannot be before period_start."})
        for f in ("kwh_exported", "kwh_imported"):
            if g(f) < 0:
                raise serializers.ValidationError({f: "Must be >= 0."})
        # Net metering: (exported - imported) kWh x tariff (millimes/kWh) / 1000 = TND
        net = (Decimal(str(g("kwh_exported"))) - Decimal(str(g("kwh_imported")))) * g("tariff_millimes_per_kwh") / Decimal(1000)
        a["net_amount_tnd"] = net.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        return a


class AgentLoopExecutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentLoopExecution
        fields = "__all__"

    def validate_confidence_score(self, v):
        if not 0 <= v <= 1:
            raise serializers.ValidationError("Must be between 0 and 1.")
        return v


class OnChainZKReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = OnChainZKReceipt
        exclude = ["salt_hex", "private_witness_json"]

    def validate_zk_commitment_hash(self, v):
        if not HASH_RE.match(v):
            raise serializers.ValidationError("Must be 0x followed by 64 hex characters.")
        return v

    def validate_tx_hash(self, v):
        if not HASH_RE.match(v):
            raise serializers.ValidationError("Must be 0x followed by 64 hex characters.")
        return v

    def validate_public_inputs_json(self, v):
        leaked = PRIVATE_KEYS & {str(k).lower() for k in (v or {})}
        if leaked:
            raise serializers.ValidationError(f"Private data must not be in public inputs: {sorted(leaked)}")
        return v


class DarjaIntentSerializer(serializers.Serializer):
    text = serializers.CharField(required=False, max_length=1000)
    node_code = serializers.CharField(required=False)
    microgrid = serializers.CharField(required=False)
    trigger_source = serializers.ChoiceField(choices=["Darja_Voice", "gRPC_Anomaly", "Scheduled_Audit"], default="Darja_Voice")
    # optional metrics forwarded to the agent (defaults live in the agent)
    feeder_load_pct = serializers.FloatField(required=False, min_value=0, max_value=300)
    pump_kw = serializers.FloatField(required=False, min_value=0, max_value=1000)
    forecast_gen_kw = serializers.FloatField(required=False, min_value=0, max_value=10000)
    pump_hours = serializers.FloatField(required=False, min_value=0, max_value=24)

    def validate_node_code(self, v):
        if not EnergyNode.objects.filter(node_code=v).exists():
            raise serializers.ValidationError("Unknown node_code.")
        return v

    def validate(self, a):
        if not a.get("text") and not a.get("node_code"):
            raise serializers.ValidationError("Provide 'text' or 'node_code'.")
        return a


class ExternalIrradianceSerializer(serializers.Serializer):
    microgrid = serializers.CharField(help_text="Micro-grid name or governorate")
    irradiance_wm2 = serializers.FloatField(min_value=0, max_value=1500)
    timestamp = serializers.DateTimeField(required=False)

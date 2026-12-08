"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.db.models import Q
from django.db import transaction
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .agent_bridge import call_agent
from .models import (AgentLoopExecution, AnomalyAndForecastEvent, EnergyNode, MicroGrid,
                     NetMeterSettlement, OnChainZKReceipt, PumpSchedule, StakeholderUser, TelemetryReading)
from .permissions import ALL_ROLES, role_policy
from .serializers import (AgentLoopExecutionSerializer, AnomalyAndForecastEventSerializer, DarjaIntentSerializer,
                          EnergyNodeSerializer, ExternalIrradianceSerializer, MicroGridSerializer,
                          NetMeterSettlementSerializer, OnChainZKReceiptSerializer, PumpScheduleSerializer,
                          TelemetryReadingSerializer)

Role = StakeholderUser.Role
ADMIN = (Role.GRID_ADMIN,)
AGENT_ADMIN = (Role.AGENT_SERVICE, Role.GRID_ADMIN)
WRITERS = (Role.PROSUMER, Role.AGENT_SERVICE, Role.GRID_ADMIN)
AUDIT_VIEW = (Role.STEG_AUDITOR, Role.GRID_ADMIN, Role.AGENT_SERVICE)


class ScopedMixin:
    """A PROSUMER only sees the data linked to herself (ORM lookup in `prosumer_scope`)."""
    prosumer_scope = None

    def get_queryset(self):
        qs = super().get_queryset()
        if self.prosumer_scope and self.request.user.role == Role.PROSUMER:
            qs = qs.filter(**{self.prosumer_scope: self.request.user}).distinct()
        return qs


class OwnNodeWriteMixin:
    """A PROSUMER may only write data for nodes she owns."""
    save_extra = {}

    def _check_own_nodes(self, serializer):
        user = self.request.user
        if user.role != Role.PROSUMER:
            return
        data = serializer.validated_data
        items = data if isinstance(data, list) else [data]
        if any("node" in i and i["node"].owner_id != user.id for i in items):
            raise PermissionDenied("You can only write data for your own nodes.")

    def perform_create(self, serializer):
        self._check_own_nodes(serializer)
        with transaction.atomic():
            serializer.save(**self.save_extra)

    def perform_update(self, serializer):
        self._check_own_nodes(serializer)
        serializer.save()


class FullViewSet(ScopedMixin, viewsets.ModelViewSet):
    pass


class AppendOnlyViewSet(ScopedMixin, mixins.CreateModelMixin, mixins.ListModelMixin,
                        mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Create / list / retrieve only: audit data can never be edited or deleted through the API."""


class MicroGridViewSet(FullViewSet):
    queryset = MicroGrid.objects.all().order_by("name")
    serializer_class = MicroGridSerializer
    permission_classes = [role_policy(ALL_ROLES, ADMIN)]
    prosumer_scope = "members"
    filterset_fields = ["governorate"]
    search_fields = ["name", "governorate"]


class EnergyNodeViewSet(FullViewSet):
    queryset = EnergyNode.objects.select_related("microgrid").order_by("node_code")
    serializer_class = EnergyNodeSerializer
    permission_classes = [role_policy(ALL_ROLES, ADMIN)]
    prosumer_scope = "owner"
    filterset_fields = {"microgrid": ["exact"], "microgrid__governorate": ["exact"], "site_type": ["exact"]}
    search_fields = ["node_code"]


class TelemetryReadingViewSet(OwnNodeWriteMixin, AppendOnlyViewSet):
    queryset = TelemetryReading.objects.select_related("node").order_by("-timestamp")
    serializer_class = TelemetryReadingSerializer
    permission_classes = [role_policy(ALL_ROLES, WRITERS)]
    prosumer_scope = "node__owner"
    save_extra = {"ingestion_protocol": "REST"}
    filterset_fields = {"node__node_code": ["exact"], "metric_type": ["exact"], "timestamp": ["gte", "lte"]}
    ordering_fields = ["timestamp"]

    def get_serializer(self, *args, **kwargs):
        if isinstance(kwargs.get("data"), list):  # bulk ingestion: POST a JSON list
            kwargs["many"] = True
        return super().get_serializer(*args, **kwargs)


class AnomalyViewSet(AppendOnlyViewSet):
    queryset = AnomalyAndForecastEvent.objects.select_related("node").order_by("-detected_at")
    serializer_class = AnomalyAndForecastEventSerializer
    permission_classes = [role_policy(ALL_ROLES, AGENT_ADMIN)]
    prosumer_scope = "node__owner"
    filterset_fields = {"node__node_code": ["exact"], "severity": ["exact"], "anomaly_type": ["exact"],
                        "detected_at": ["gte", "lte"]}


class PumpScheduleViewSet(OwnNodeWriteMixin, FullViewSet):
    queryset = PumpSchedule.objects.select_related("node").order_by("-created_at")
    serializer_class = PumpScheduleSerializer
    permission_classes = [role_policy(ALL_ROLES, WRITERS)]
    prosumer_scope = "node__owner"
    filterset_fields = {"node__node_code": ["exact"], "status": ["exact"]}


class NetMeterSettlementViewSet(OwnNodeWriteMixin, FullViewSet):
    queryset = NetMeterSettlement.objects.select_related("node").order_by("-period_end")
    serializer_class = NetMeterSettlementSerializer
    permission_classes = [role_policy(ALL_ROLES, WRITERS)]
    prosumer_scope = "node__owner"
    filterset_fields = {"node__node_code": ["exact"], "status": ["exact"],
                        "period_start": ["gte"], "period_end": ["lte"]}


class AgentExecutionViewSet(AppendOnlyViewSet):
    queryset = AgentLoopExecution.objects.all().order_by("-created_at")
    serializer_class = AgentLoopExecutionSerializer
    permission_classes = [role_policy(AUDIT_VIEW, AGENT_ADMIN)]
    filterset_fields = {"thread_id": ["exact"], "trigger_source": ["exact"]}


class ZKReceiptViewSet(AppendOnlyViewSet):
    queryset = OnChainZKReceipt.objects.all().order_by("-id")
    serializer_class = OnChainZKReceiptSerializer
    permission_classes = [role_policy(AUDIT_VIEW, AGENT_ADMIN)]
    filterset_fields = {"tx_hash": ["exact"], "network_name": ["exact"], "is_verified_on_chain": ["exact"]}

    @action(detail=True, methods=["post"],
            permission_classes=[role_policy((), (Role.STEG_AUDITOR, Role.GRID_ADMIN))])
    def verify(self, request, pk=None):
        """Recompute the off-chain commitment; require a receipt recorded as anchored first.

        This checks the witness and salt against the stored commitment. It does not
        independently query the blockchain or verify a zk-SNARK proof.
        Neither the witness nor the salt is ever returned.
        """
        receipt = self.get_object()
        if receipt.network_name == "MOCK" or not receipt.is_verified_on_chain:
            return Response(
                {"verified": False, "detail": "This receipt is not recorded as anchored on-chain."},
                status=409,
            )
        if not receipt.salt_hex or not receipt.private_witness_json:
            return Response({"detail": "No private witness stored for this receipt."}, status=409)
        try:
            from contracts.web3_zk_client import verify_commitment  # Ritej's Trust Layer
        except Exception:
            return Response({"detail": "Verifier unavailable (contracts.web3_zk_client not importable)."}, status=503)
        try:
            ok = bool(verify_commitment(receipt.private_witness_json, receipt.salt_hex,
                                        receipt.zk_commitment_hash))
        except Exception:
            return Response({"verified": False, "detail": "Verification failed (invalid witness or salt)."})
        return Response({"verified": ok, "commitment_hash": receipt.zk_commitment_hash, "tx_hash": receipt.tx_hash})


class DarjaIntentView(APIView):
    """POST a farmer message (Darja / French) or a node alert -> runs the agent (contract C4)."""
    permission_classes = [role_policy((), WRITERS)]

    def post(self, request):
        s = DarjaIntentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        payload = dict(s.validated_data)
        if "microgrid" not in payload and request.user.microgrid_id:
            payload["microgrid"] = request.user.microgrid.name
        grid = None
        if payload.get("node_code"):
            node = EnergyNode.objects.select_related("microgrid").filter(node_code=payload["node_code"]).first()
            grid = node.microgrid if node else None
            if node and node.pump_kw and "pump_kw" not in payload:
                payload["pump_kw"] = node.pump_kw  # installed pump power of the node
        if grid is None and payload.get("microgrid"):
            grid = MicroGrid.objects.filter(name__iexact=payload["microgrid"]).first()
        if grid is None and request.user.microgrid_id:
            grid = request.user.microgrid
        if grid is not None:
            payload.update(microgrid=grid.name, daily_export_limit_kwh=grid.daily_export_limit_kwh,
                           feeder_capacity_kw=grid.feeder_capacity_kw)
        result = call_agent(payload)
        with transaction.atomic():
            execution = AgentLoopExecution.objects.create(
                thread_id=result["thread_id"], trigger_source=payload["trigger_source"],
                darja_transcript=payload.get("text", ""), parsed_intent_json=result.get("parsed_intent") or {},
                mcp_tools_invoked=result.get("mcp_tools_invoked") or [], skills_executed=result.get("skills_executed") or [],
                trace_json=result.get("trace") or [], final_recommendation=result.get("final_recommendation") or "",
                confidence_score=result.get("confidence") or 0.0)
            if result.get("tx_hash") and result.get("commitment_hash"):
                OnChainZKReceipt.objects.create(
                    agent_execution=execution, zk_commitment_hash=result["commitment_hash"],
                    public_inputs_json=result.get("mcp_decision") or {}, tx_hash=result["tx_hash"],
                    block_number=result.get("block_number") or 0,
                    salt_hex=result.get("salt") or "", private_witness_json=result.get("private_witness") or {},
                    network_name="MOCK" if result.get("mock") else "Foundry-Anvil-Local",
                    is_verified_on_chain=not bool(result.get("mock", False)))
        public = {k: v for k, v in result.items() if k not in ("salt", "private_witness")}
        return Response({"execution_id": execution.id, **public})


class ExternalIrradianceView(APIView):
    """Called by the daily n8n Open-Meteo workflow: stores irradiance for the micro-grid's solar nodes."""
    permission_classes = [role_policy((), AGENT_ADMIN)]

    def post(self, request):
        s = ExternalIrradianceSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        grid = MicroGrid.objects.filter(Q(name__iexact=d["microgrid"]) | Q(governorate__iexact=d["microgrid"])).first()
        if grid is None:
            raise ValidationError({"microgrid": "Unknown micro-grid."})
        ts = d.get("timestamp") or timezone.now()
        created = TelemetryReading.objects.bulk_create([
            TelemetryReading(node=n, timestamp=ts, metric_type="IRRADIANCE", value=d["irradiance_wm2"],
                             ingestion_protocol="REST")
            for n in grid.nodes.filter(panel_kwp__gt=0)])
        return Response({"microgrid": grid.name, "readings_created": len(created)}, status=201)

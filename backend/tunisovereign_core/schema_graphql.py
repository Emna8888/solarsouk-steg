"""GraphQL gateway (/graphql/).

One query can go MicroGrid -> Nodes -> latest anomalies -> agent execution -> on-chain receipt.
Each relation is loaded with a DataLoader, so the number of SQL queries stays constant (no N+1).

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import strawberry
from asgiref.sync import sync_to_async
from django.db.models import F, Window
from django.db.models.functions import RowNumber
from django.views.decorators.csrf import csrf_exempt
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from strawberry.dataloader import DataLoader
from strawberry.django.views import AsyncGraphQLView
from strawberry.scalars import JSON
from strawberry.types import Info

from .models import (AgentLoopExecution, AnomalyAndForecastEvent, EnergyNode, MicroGrid,
                     OnChainZKReceipt, StakeholderUser)

Role = StakeholderUser.Role
AUDIT_ROLES = (Role.STEG_AUDITOR, Role.GRID_ADMIN, Role.AGENT_SERVICE)
MAX_ANOMALIES = 10  # "latest 10 anomalies" per node


def can_audit(user) -> bool:
    return bool(user) and user.role in AUDIT_ROLES


# ---------------------------------------------------------------- DataLoaders (one per relation)
@dataclass
class Loaders:
    nodes_by_microgrid: DataLoader
    anomalies_by_node: DataLoader
    execution: DataLoader
    receipt_by_execution: DataLoader


def make_loaders(user) -> Loaders:
    async def nodes_by_microgrid(keys):
        def fetch():
            qs = EnergyNode.objects.filter(microgrid_id__in=keys).order_by("node_code")
            if user.role == Role.PROSUMER:
                qs = qs.filter(owner=user)  # a prosumer only sees her own nodes
            grouped = defaultdict(list)
            for node in qs:
                grouped[node.microgrid_id].append(node)
            return [grouped.get(k, []) for k in keys]
        return await sync_to_async(fetch)()

    async def anomalies_by_node(keys):
        def fetch():
            # ONE query for all nodes: a window function keeps the latest 10 rows per node.
            qs = (AnomalyAndForecastEvent.objects.filter(node_id__in=keys)
                  .annotate(rn=Window(expression=RowNumber(), partition_by=[F("node_id")],
                                      order_by=[F("detected_at").desc(), F("id").desc()]))
                  .filter(rn__lte=MAX_ANOMALIES)
                  .order_by("node_id", "-detected_at", "-id"))
            grouped = defaultdict(list)
            for a in qs:
                grouped[a.node_id].append(a)
            return [grouped.get(k, []) for k in keys]
        return await sync_to_async(fetch)()

    async def execution(keys):
        def fetch():
            found = AgentLoopExecution.objects.in_bulk(keys)
            return [found.get(k) for k in keys]
        return await sync_to_async(fetch)()

    async def receipt_by_execution(keys):
        def fetch():
            found = {r.agent_execution_id: r
                     for r in OnChainZKReceipt.objects.filter(agent_execution_id__in=keys)}
            return [found.get(k) for k in keys]
        return await sync_to_async(fetch)()

    return Loaders(
        nodes_by_microgrid=DataLoader(load_fn=nodes_by_microgrid),
        anomalies_by_node=DataLoader(load_fn=anomalies_by_node),
        execution=DataLoader(load_fn=execution),
        receipt_by_execution=DataLoader(load_fn=receipt_by_execution),
    )


# ---------------------------------------------------------------- GraphQL types
@strawberry.type
class ReceiptType:
    id: strawberry.ID
    zk_commitment_hash: str
    tx_hash: str
    block_number: int
    network_name: str
    is_verified_on_chain: bool
    public_inputs_json: JSON  # public numbers only (decision D5)


@strawberry.type
class AgentExecutionType:
    id: strawberry.ID
    thread_id: str
    trigger_source: str
    final_recommendation: str
    confidence_score: float
    created_at: datetime
    trace_json: JSON  # node-by-node reasoning trace (the transcript is never exposed)

    @strawberry.field
    async def receipt(self, info: Info) -> Optional[ReceiptType]:
        ctx = info.context
        if not can_audit(ctx.user):
            return None
        return await ctx.loaders.receipt_by_execution.load(self.id)


@strawberry.type
class AnomalyType:
    id: strawberry.ID
    anomaly_type: str
    severity: str
    isolation_forest_score: float
    forecasted_deficit_24h: float
    detected_at: datetime

    @strawberry.field
    async def agent_execution(self, info: Info) -> Optional[AgentExecutionType]:
        ctx = info.context
        if self.agent_execution_id is None or not can_audit(ctx.user):
            return None
        return await ctx.loaders.execution.load(self.agent_execution_id)


@strawberry.type
class NodeType:
    id: strawberry.ID
    node_code: str
    site_type: str
    panel_kwp: float
    battery_kwh: float
    pump_kw: float
    is_pump_active: bool

    @strawberry.field
    async def latest_anomalies(self, info: Info, limit: int = 10) -> list[AnomalyType]:
        rows = await info.context.loaders.anomalies_by_node.load(self.id)
        return rows[: max(0, min(limit, MAX_ANOMALIES))]


@strawberry.type
class MicroGridType:
    id: strawberry.ID
    name: str
    governorate: str
    feeder_capacity_kw: float
    daily_export_limit_kwh: float

    @strawberry.field
    async def nodes(self, info: Info) -> list[NodeType]:
        return await info.context.loaders.nodes_by_microgrid.load(self.id)


def require_user(info: Info):
    user = info.context.user
    if user is None:
        raise PermissionError("Authentication required: send 'Authorization: Bearer <access token>'.")
    return user


@strawberry.type
class Query:
    @strawberry.field
    async def microgrids(self, info: Info, governorate: Optional[str] = None) -> list[MicroGridType]:
        user = require_user(info)
        qs = MicroGrid.objects.order_by("name")
        if governorate:
            qs = qs.filter(governorate__iexact=governorate)
        if user.role == Role.PROSUMER:
            qs = qs.filter(members=user)
        return await sync_to_async(list)(qs)

    @strawberry.field
    async def zk_receipt(self, info: Info, tx_hash: str) -> Optional[ReceiptType]:
        """Used by the dashboard's blockchain verifier panel."""
        user = require_user(info)
        if not can_audit(user):
            raise PermissionError("Receipts are visible to auditors, admins and the agent only.")
        return await sync_to_async(OnChainZKReceipt.objects.filter(tx_hash=tx_hash).first)()


schema = strawberry.Schema(query=Query)


# ---------------------------------------------------------------- JWT-protected async view
@dataclass
class GQLContext:
    request: Any
    response: Any
    user: Any
    loaders: Optional[Loaders]


def _authenticate(request):
    try:
        result = JWTAuthentication().authenticate(request)
    except (AuthenticationFailed, TokenError):
        return None
    return result[0] if result else None


class JWTAsyncGraphQLView(AsyncGraphQLView):
    async def get_context(self, request, response):
        user = await sync_to_async(_authenticate)(request)
        return GQLContext(request=request, response=response, user=user,
                          loaders=make_loaders(user) if user else None)


graphql_view = csrf_exempt(JWTAsyncGraphQLView.as_view(schema=schema))

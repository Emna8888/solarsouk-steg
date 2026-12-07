"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.core.management.base import BaseCommand
from tunisovereign_core.models import EnergyNode, MicroGrid, StakeholderUser

MICROGRIDS = [
    ("TOZ", "Tozeur Solar Co-op", "Tozeur", 500, 3000),
    ("KEB", "Kebili Solar Co-op", "Kebili", 450, 2700),
    ("TAT", "Tataouine Solar Co-op", "Tataouine", 400, 2400),
    ("SFX", "Sfax Solar Co-op", "Sfax", 600, 3500),
]
NODES = [  # suffix, site type, panel kWp, battery kWh, pump kW
    ("FARM-01", EnergyNode.SiteType.FARM, 50, 40, 0),
    ("SME-01", EnergyNode.SiteType.SME, 30, 20, 0),
    ("PUMP-01", EnergyNode.SiteType.PUMP, 20, 0, 15),
]
R = StakeholderUser.Role
USERS = [
    ("prosumer_toz", R.PROSUMER, "Tozeur", "TOZ"),
    ("auditor1", R.STEG_AUDITOR, "Tunis", None),
    ("admin1", R.GRID_ADMIN, "Tunis", None),
    ("agent_service", R.AGENT_SERVICE, "Tunis", None),
]
DEMO_PASSWORD = "Demo12345!"  # dev/demo only


class Command(BaseCommand):
    help = "Create demo micro-grids, energy nodes and one user per role (idempotent)"

    def handle(self, *args, **opts):
        grids = {}
        for prefix, name, gov, cap, limit in MICROGRIDS:
            g, _ = MicroGrid.objects.get_or_create(
                name=name, defaults=dict(governorate=gov, feeder_capacity_kw=cap, daily_export_limit_kwh=limit))
            grids[prefix] = g
            for suffix, site, kwp, batt, pump in NODES:
                EnergyNode.objects.get_or_create(
                    node_code=f"{prefix}-{suffix}",
                    defaults=dict(microgrid=g, site_type=site, panel_kwp=kwp, battery_kwh=batt, pump_kw=pump))
        for username, role, gov, prefix in USERS:
            u, created = StakeholderUser.objects.get_or_create(
                username=username, defaults=dict(role=role, governorate=gov, microgrid=grids.get(prefix)))
            if created:
                u.set_password(DEMO_PASSWORD)
                if role == R.GRID_ADMIN:
                    u.is_staff = u.is_superuser = True
                u.save()
        EnergyNode.objects.filter(node_code="TOZ-FARM-01", owner__isnull=True).update(
            owner=StakeholderUser.objects.get(username="prosumer_toz"))
        self.stdout.write(self.style.SUCCESS(
            f"Seed OK: {MicroGrid.objects.count()} micro-grids, {EnergyNode.objects.count()} nodes, "
            f"{StakeholderUser.objects.count()} users (password: {DEMO_PASSWORD})"))

"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import sys
import types
from unittest.mock import Mock, patch

from django.test import TestCase

from tunisovereign_core.models import AnomalyAndForecastEvent, EnergyNode, MicroGrid

class AlertSignalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        grid = MicroGrid.objects.create(name="Kebili Co-op", governorate="Kebili",
                                        feeder_capacity_kw=450, daily_export_limit_kwh=2700)
        cls.node = EnergyNode.objects.create(microgrid=grid, node_code="KEB-PUMP-01", site_type="PUMP", pump_kw=15)

    def setUp(self):
        self.helper = Mock(return_value=True)
        fake = types.SimpleNamespace(send_critical_anomaly_alert=self.helper)
        patcher = patch.dict(sys.modules, {"tunisovereign_core.n8n_alerts": fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, severity):
        with self.captureOnCommitCallbacks(execute=True):
            return AnomalyAndForecastEvent.objects.create(
                node=self.node, anomaly_type="FEEDER_OVERLOAD", severity=severity,
                isolation_forest_score=-0.5, forecasted_deficit_24h=12.5)

    def test_new_critical_event_calls_the_helper_once_with_the_event(self):
        event = self.make("CRITICAL")
        self.helper.assert_called_once_with(event)

    def test_non_critical_events_do_not_alert(self):
        self.make("LOW")
        self.make("MEDIUM")
        self.helper.assert_not_called()

    def test_updating_an_existing_event_does_not_alert_again(self):
        event = self.make("CRITICAL")
        with self.captureOnCommitCallbacks(execute=True):
            event.forecasted_deficit_24h = 99
            event.save()
        self.assertEqual(self.helper.call_count, 1)

    def test_a_failing_helper_never_breaks_event_creation(self):
        self.helper.side_effect = RuntimeError("n8n is down")
        event = self.make("CRITICAL")
        self.assertTrue(AnomalyAndForecastEvent.objects.filter(pk=event.pk).exists())

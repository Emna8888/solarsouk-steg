"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""


import unittest
from types import SimpleNamespace

from backend.tunisovereign_core.ml_anomaly import (
    TunisianTelemetryAnomalyEngine,
    forecast_peak_load,
)
from grpc_service.server import verify_signature, ALLOWED_METRICS


class TestForecast(unittest.TestCase):
    def test_forecast_returns_24_hours(self):
        loads = [
            40, 45, 50, 55, 60, 65, 70, 75,
            80, 85, 90, 95, 90, 85, 80, 75,
            70, 65, 60, 55, 50, 45, 42, 40,
        ]

        result = forecast_peak_load(loads)

        self.assertEqual(result["horizon_hours"], 24)
        self.assertEqual(len(result["forecast_loads"]), 24)
        self.assertEqual(result["predicted_peak_load_pct"], 95.0)
        self.assertEqual(result["peak_hour_ahead"], 12)

    def test_forecast_rejects_insufficient_data(self):
        with self.assertRaises(ValueError):
            forecast_peak_load([10, 20, 30])


class TestAnomalyEngine(unittest.TestCase):
    def test_feeder_overload_is_detected(self):
        engine = TunisianTelemetryAnomalyEngine()

        result = engine.score_reading({
            "node_code": "TEST-01",
            "metric_type": "FEEDER_LOAD_PCT",
            "value": 112.0,
        })

        self.assertTrue(result["is_anomaly"])
        self.assertTrue(result["rule_anomaly"])

    def test_voltage_sag_is_detected(self):
        engine = TunisianTelemetryAnomalyEngine()

        result = engine.score_reading({
            "node_code": "TEST-01",
            "metric_type": "VOLTAGE",
            "value": 175.0,
        })

        self.assertTrue(result["is_anomaly"])
        self.assertTrue(result["rule_anomaly"])

    def test_unknown_metric_is_rejected(self):
        engine = TunisianTelemetryAnomalyEngine()

        with self.assertRaises(ValueError):
            engine.score_reading({
                "node_code": "TEST-01",
                "metric_type": "UNKNOWN",
                "value": 10.0,
            })

    def test_benchmark_returns_evaluation_metrics(self):
        engine = TunisianTelemetryAnomalyEngine()
        result = engine.fit_and_evaluate_synthetic_benchmark(100)

        self.assertEqual(result["samples"], 100)
        self.assertGreater(result["injected_anomalies"], 0)

        for metric in ("precision", "recall", "f1_score"):
            self.assertGreaterEqual(result[metric], 0.0)
            self.assertLessEqual(result[metric], 1.0)


class TestGrpcSecurity(unittest.TestCase):
    def test_valid_hmac_is_accepted(self):
        packet = SimpleNamespace(
            node_code="TEST-01",
            governorate="Sousse",
            metric_type="VOLTAGE",
            value=230.0,
            iso_timestamp="2026-11-29T10:00:00+00:00",
            signature_hmac="",
        )

        import hashlib
        import hmac
        import os

        secret = os.getenv(
            "TELEMETRY_HMAC_SECRET",
            "tunisovereign-hmac",
        )
        payload = (
            f"{packet.node_code}|{packet.governorate}|"
            f"{packet.metric_type}|{packet.value:.2f}|"
            f"{packet.iso_timestamp}"
        )

        packet.signature_hmac = hmac.new(
            secret.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        self.assertTrue(verify_signature(packet))

    def test_invalid_hmac_is_rejected(self):
        packet = SimpleNamespace(
            node_code="TEST-01",
            governorate="Sousse",
            metric_type="VOLTAGE",
            value=230.0,
            iso_timestamp="2026-11-29T10:00:00+00:00",
            signature_hmac="invalid-signature",
        )

        self.assertFalse(verify_signature(packet))

    def test_allowed_metrics_contains_six_metrics(self):
        self.assertEqual(len(ALLOWED_METRICS), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)

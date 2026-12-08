"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from collections import defaultdict, deque

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_score, recall_score, f1_score

METRIC_TYPES = [
    "GEN_KW",
    "BATT_SOC",
    "PUMP_KW",
    "VOLTAGE",
    "FEEDER_LOAD_PCT",
    "IRRADIANCE",
]

# Thresholds from docs/CONTRACTS.md (decision D4)
FEEDER_LIMIT_PCT = 92.0
VOLTAGE_MIN = 206.8   # 220 V - 6 %
VOLTAGE_MAX = 233.2   # 220 V + 6 %

# Generation drop rule (D4): generation > 30 % below what the sun allows.
PANEL_KWP = 12.0              # reference panel size used by the simulator
GEN_DROP_RATIO = 0.70         # alarm if GEN_KW < 70 % of the expected value
GEN_DROP_MIN_IRRADIANCE = 300.0

# The rolling Z-score only suits metrics without a strong daily cycle.
# On GEN_KW / IRRADIANCE it fires every sunrise (false alarms).
Z_SCORE_METRICS = ("VOLTAGE",)
Z_MIN_HISTORY = 8   # a Z-score on fewer values is too unstable


class TunisianTelemetryAnomalyEngine:
    """
    SolarSouk-STEG anomaly detector:
    domain rules + rolling Z-score + Isolation Forest.
    """

    def __init__(
        self,
        contamination: float = 0.05,
        random_state: int = 42,
        window_size: int = 12,
        z_threshold: float = 3.0,
        z_metrics=Z_SCORE_METRICS,
    ):
        self.z_metrics = tuple(z_metrics)
        self.model = IsolationForest(
            n_estimators=150,
            contamination=contamination,
            random_state=random_state,
        )
        self.window_size = window_size
        self.z_threshold = z_threshold
        self.history = defaultdict(
            lambda: deque(maxlen=self.window_size)
        )
        self.is_fitted = False

    @staticmethod
    def _make_features(readings):
        """Convert readings into a consistent six-feature vector."""
        return [
            float(readings.get(metric, 0.0))
            for metric in METRIC_TYPES
        ]

    def fit(self, normal_readings):
        """
        Train on a collection of normal readings.
        Each item is a dict containing the six solar metrics.
        """
        if len(normal_readings) < 2:
            raise ValueError("At least two readings are required to fit.")

        X = np.asarray(
            [self._make_features(r) for r in normal_readings],
            dtype=float,
        )

        self.model.fit(X)
        self.is_fitted = True
        return self

    def rolling_z_score(self, metric_type, value, node_code="default"):
        """
        Compare a value with previous values of the same metric
        for the same node. The current value is not included in
        its own baseline.
        """
        key = (node_code, metric_type)
        previous = self.history[key]

        score = 0.0
        is_anomaly = False

        if metric_type not in self.z_metrics:
            return {"is_anomaly": False, "z_score": 0.0}

        if len(previous) >= Z_MIN_HISTORY:
            values = np.asarray(previous, dtype=float)
            mean = float(np.mean(values))
            std = float(np.std(values))

            if std > 1e-9:
                score = abs(float(value) - mean) / std
                is_anomaly = score >= self.z_threshold
            else:
                # A constant baseline should still detect a
                # substantial change from that baseline.
                is_anomaly = not np.isclose(
                    float(value), mean, atol=1e-6
                )
                score = (
                    float("inf")
                    if is_anomaly
                    else 0.0
                )

        previous.append(float(value))

        return {
            "is_anomaly": bool(is_anomaly),
            "z_score": (
                round(score, 4)
                if np.isfinite(score)
                else None
            ),
        }

    def score_reading(self, reading):
        """
        Score one incoming telemetry packet (used by the gRPC server).

        Isolation Forest requires a fitted model. Rolling Z-score
        works online using previous values of the same metric.
        """
        metric = reading["metric_type"]
        value = float(reading["value"])
        node_code = reading.get("node_code", "default")

        if metric not in METRIC_TYPES:
            raise ValueError(f"Unsupported metric: {metric}")

        z_result = self.rolling_z_score(
            metric,
            value,
            node_code=node_code,
        )

        # Domain rules (D4): feeder > 92 %, voltage outside 220 V +/- 6 %,
        # generation more than 30 % below what the irradiance allows.
        rule_anomaly = (
            (metric == "FEEDER_LOAD_PCT" and value > FEEDER_LIMIT_PCT)
            or (
                metric == "VOLTAGE"
                and not (VOLTAGE_MIN <= value <= VOLTAGE_MAX)
            )
        )
        if (
            metric == "GEN_KW"
            and reading.get("_irradiance_known", True)
            and "IRRADIANCE" in reading
        ):
            irradiance = float(reading["IRRADIANCE"])
            if irradiance >= GEN_DROP_MIN_IRRADIANCE:
                expected = PANEL_KWP * irradiance / 1000.0
                if value < GEN_DROP_RATIO * expected:
                    rule_anomaly = True

        isolation_anomaly = False
        if self.is_fitted:
            features = self._make_features(reading)
            prediction = self.model.predict([features])[0]
            isolation_anomaly = prediction == -1

        detected = (
            rule_anomaly
            or z_result["is_anomaly"]
            or isolation_anomaly
        )

        return {
            "is_anomaly": bool(detected),
            "rule_anomaly": bool(rule_anomaly),
            "rolling_z_anomaly": z_result["is_anomaly"],
            "z_score": z_result["z_score"],
            "isolation_forest_anomaly": bool(isolation_anomaly),
        }

    def fit_and_evaluate_synthetic_benchmark(
        self, n_samples: int = 500
    ) -> dict:
        """
        Reproducible synthetic benchmark.

        Labels are used only to evaluate predictions, not as features.
        """
        if n_samples < 20:
            raise ValueError("Use at least 20 samples.")

        rng = np.random.default_rng(42)
        hours = np.arange(n_samples) % 24
        daylight = np.maximum(
            0.0,
            np.sin(np.pi * (hours - 6) / 12.0),
        )
        irradiance = np.clip(
            900.0 * daylight + rng.normal(0, 20, n_samples),
            0,
            1000,
        )
        gen_kw = np.maximum(
            0.0,
            12.0 * irradiance / 1000.0
            + rng.normal(0, 0.25, n_samples),
        )
        batt_soc = np.clip(
            60 + 15 * np.sin(2 * np.pi * hours / 24)
            + rng.normal(0, 2, n_samples),
            15,
            100,
        )
        pump_kw = np.maximum(
            0.0, 5.0 + rng.normal(0, 0.5, n_samples)
        )
        voltage = 230.0 + rng.normal(0, 2, n_samples)
        feeder_load = (
            55.0 + 15.0 * daylight + rng.normal(0, 3, n_samples)
        )

        X = np.column_stack([
            gen_kw,
            batt_soc,
            pump_kw,
            voltage,
            feeder_load,
            irradiance,
        ])

        y_true = np.zeros(n_samples, dtype=int)
        anomaly_count = max(3, int(n_samples * 0.06))
        anomaly_indices = rng.choice(
            n_samples,
            size=anomaly_count,
            replace=False,
        )

        for idx in anomaly_indices:
            scenario = idx % 3
            y_true[idx] = 1

            if scenario == 0:
                feeder_load[idx] = 112.0
                X[idx, 4] = 112.0
            elif scenario == 1:
                voltage[idx] = 175.0
                X[idx, 3] = 175.0
            else:
                # Generation failure under strong sunlight.
                irradiance[idx] = 850.0
                gen_kw[idx] = 0.0
                X[idx, 0] = 0.0
                X[idx, 5] = 850.0

        # Fit on the generated dataset and predict its anomalies.
        # This is a smoke benchmark, not a held-out generalization test.
        preds_raw = self.model.fit_predict(X)
        y_pred = (preds_raw == -1).astype(int)

        self.is_fitted = True

        return {
            "samples": int(n_samples),
            "injected_anomalies": int(y_true.sum()),
            "detected_anomalies": int(y_pred.sum()),
            "precision": round(
                float(precision_score(
                    y_true, y_pred, zero_division=0
                )), 4
            ),
            "recall": round(
                float(recall_score(
                    y_true, y_pred, zero_division=0
                )), 4
            ),
            "f1_score": round(
                float(f1_score(
                    y_true, y_pred, zero_division=0
                )), 4
            ),
        }


def forecast_peak_load(hourly_loads, horizon=24):
    """
    Baseline forecast using the latest 24 hourly load observations.
    Returns the forecast for the next hours and the predicted peak.
    """
    if horizon < 1:
        raise ValueError("horizon must be at least 1.")

    loads = np.asarray(hourly_loads, dtype=float)

    if len(loads) < 24:
        raise ValueError(
            "At least 24 hourly load observations are required."
        )

    if not np.all(np.isfinite(loads)):
        raise ValueError("Load observations must be finite numbers.")

    # Repeat the latest daily profile as a seasonal baseline.
    last_day = loads[-24:]
    forecast = np.resize(last_day, horizon).astype(float)

    # If 48 hours are available, adjust the forecast using the
    # average difference between the latest day and the previous day.
    if len(loads) >= 48:
        previous_day = loads[-48:-24]
        daily_trend = float(np.mean(last_day - previous_day))
        hourly_adjustment = daily_trend / 24.0

        forecast += hourly_adjustment * np.arange(1, horizon + 1)

    forecast = np.maximum(forecast, 0.0)

    return {
        "horizon_hours": horizon,
        "forecast_loads": np.round(forecast, 2).tolist(),
        "predicted_peak_load_pct": round(float(np.max(forecast)), 2),
        "peak_hour_ahead": int(np.argmax(forecast) + 1),
        "method": "seasonal_baseline",
    }


"""
Bel tounsi : chnowa taamel ?
- Ta5ou les dernières 24 heures de charge.
- Tista3mel profil el nhar elli fet comme estimation pour les prochaines 24 heures.
- Ken fama 48 heures de données, ta5ou zeda el tendance bin nharin.
"""


# ---------------------------------------------------------------------------
# Contract C3 (docs/CONTRACTS.md): module-level function used by the agent.
#   score_reading(node_code, metric, value)
#     -> {"score": float, "severity": "LOW"|"MEDIUM"|"CRITICAL",
#         "forecast_24h": float}
# ---------------------------------------------------------------------------

# Typical normal values, used to fill the metrics we have not received yet.
NORMAL_DEFAULTS = {
    "GEN_KW": 6.0,
    "BATT_SOC": 60.0,
    "PUMP_KW": 5.0,
    "VOLTAGE": 230.0,
    "FEEDER_LOAD_PCT": 60.0,
    "IRRADIANCE": 500.0,
}

_engine = None
_latest = defaultdict(dict)  # node_code -> last known value per metric
_feeder_history = defaultdict(lambda: deque(maxlen=48))


def _get_engine():
    """Create the shared engine once and train its Isolation Forest."""
    global _engine
    if _engine is None:
        _engine = TunisianTelemetryAnomalyEngine()
        _engine.fit_and_evaluate_synthetic_benchmark()
    return _engine


def score_reading(node_code: str, metric: str, value: float) -> dict:
    """Contract C3 entry point for the agent (Eya)."""
    engine = _get_engine()
    value = float(value)

    if metric not in METRIC_TYPES:
        raise ValueError(f"Unsupported metric: {metric}")

    _latest[node_code][metric] = value
    reading = {
        **NORMAL_DEFAULTS,
        **_latest[node_code],
        "node_code": node_code,
        "metric_type": metric,
        "value": value,
        "_irradiance_known": "IRRADIANCE" in _latest[node_code],
    }
    result = engine.score_reading(reading)

    # Normalise the Z-score to 0..1 (None means an infinite Z-score).
    z = result["z_score"]
    if result["rolling_z_anomaly"] and z is None:
        z_norm = 1.0
    else:
        z_norm = min(1.0, (z or 0.0) / (2 * engine.z_threshold))

    # Isolation Forest: higher = more abnormal.
    iso = 0.0
    if result["isolation_forest_anomaly"]:
        iso = float(
            -engine.model.score_samples(
                [engine._make_features(reading)]
            )[0]
        )

    score = 1.0 if result["rule_anomaly"] else max(z_norm, iso)

    if result["rule_anomaly"] or (
        result["rolling_z_anomaly"] and result["isolation_forest_anomaly"]
    ):
        severity = "CRITICAL"
    elif result["is_anomaly"]:
        severity = "MEDIUM"
    else:
        severity = "LOW"

    # 24 h forecast of the feeder load (needs 24 hourly values).
    if metric == "FEEDER_LOAD_PCT":
        _feeder_history[node_code].append(value)
    history = _feeder_history[node_code]
    forecast = 0.0
    if len(history) >= 24:
        forecast = forecast_peak_load(list(history))[
            "predicted_peak_load_pct"
        ]

    return {
        "score": round(min(1.0, score), 4),
        "severity": severity,
        "forecast_24h": float(forecast),
    }


if __name__ == "__main__":
    engine = TunisianTelemetryAnomalyEngine()
    metrics = engine.fit_and_evaluate_synthetic_benchmark()
    print("Solar anomaly evaluation metrics:", metrics)



"""
Bel tounsi : chnowa taamel ?
- Ta5ou les dernières 24 heures de charge.
- Tista3mel profil el nhar elli fet comme estimation pour les prochaines 24 heures.
- Ken fama 48 heures de données, ta5ou zeda el tendance bin nharin.
-
"""

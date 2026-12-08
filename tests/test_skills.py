"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import agent.skills.tunisovereign_skills as skills_module
from agent.langgraph_agent import run_agent
from agent import ledger

from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    IrradianceAndLoadForecasterSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill,

)
from mcp_server.tunisovereign_mcp import get_feeder_policy

NODE = "KEB-PUMP-01"
INTENT_18H = {"requested_start": "18:00", "node_code": NODE, "microgrid": "Kebili"}


# ---------- Skill 1 : DarjaIntentParserSkill ----------

def test_parser_explicit_time():
    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE)
    assert r["device"] == "pump"
    assert r["requested_start"] == "18:00"


def test_parser_hour_with_h_and_minutes():
    r = DarjaIntentParserSkill().execute("ndhaw el pompa 18h30", NODE)
    assert r["requested_start"] == "18:30"


def test_parser_soir_means_18h():
    r = DarjaIntentParserSkill().execute("pompe ce soir", NODE)
    assert r["requested_start"] == "18:00"


def test_parser_ignores_year_2018():
    r = DarjaIntentParserSkill().execute("2018 pompa", NODE)
    assert r["requested_start"] != "18:00"


def test_parser_passes_microgrid():
    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE, "Kebili")
    assert r["microgrid"] == "Kebili"


# ---------- Skill 2 : PumpPeakShavingOptimizerSkill ----------

def test_optimizer_refuses_heavy_pump():
    r = PumpPeakShavingOptimizerSkill().execute(INTENT_18H, extra_kw=80)
    assert r["feeder_load_after_pct"] == 110.0
    assert r["within_limit"] is False


def test_optimizer_accepts_light_pump_and_shifts():
    r = PumpPeakShavingOptimizerSkill().execute(INTENT_18H, extra_kw=40)
    assert r["pump_shift"] == {"from": "18:00", "to": "11:00"}
    assert r["feeder_load_after_pct"] == 80.0
    assert r["within_limit"] is True


def test_optimizer_keeps_solar_window_hour():
    intent = {"requested_start": "11:00", "node_code": NODE, "microgrid": "Kebili"}
    r = PumpPeakShavingOptimizerSkill().execute(intent, base_load_pct=60.0, extra_kw=10)
    assert r["pump_shift"]["from"] == r["pump_shift"]["to"] == "11:00"
    assert r["within_limit"] is True


def test_optimizer_carbon_credits():
    r = PumpPeakShavingOptimizerSkill().execute(INTENT_18H, extra_kw=40)
    assert r["carbon_credits_kg"] == 45.0


# ---------- Skill 3 : ZKGreenEnergyOriginProverSkill ----------

def test_zk_no_commitment_when_over_limit():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, False)
    assert r == {"commitment_hash": None, "tx_hash": None, "block_number": None}


def test_zk_hash_format():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, True, exact_kwh=60, limit_kwh=500)
    assert r["commitment_hash"].startswith("0x") and len(r["commitment_hash"]) == 66
    assert len(r["tx_hash"]) == 66


def test_zk_commitment_is_verifiable_and_binding():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, True, exact_kwh=60, limit_kwh=500)
    assert ledger.commit(r["private_witness"], r["salt"]) == r["commitment_hash"]
    tampered = {**r["private_witness"], "exact_kwh": 61}
    assert ledger.commit(tampered, r["salt"]) != r["commitment_hash"]

def test_zk_salt_makes_commitments_unique():
    s = ZKGreenEnergyOriginProverSkill()
    a = s.execute(NODE, True, exact_kwh=60, limit_kwh=500)
    b = s.execute(NODE, True, exact_kwh=60, limit_kwh=500)
    assert a["commitment_hash"] != b["commitment_hash"]


def test_zk_returns_salt_and_private_witness():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, True, exact_kwh=60, limit_kwh=500)
    assert r["private_witness"] == {"node_id": NODE, "exact_kwh": 60, "limit_kwh": 500}
    assert len(r["salt"]) == 32


def test_zk_refuses_when_energy_exceeds_daily_limit():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, True, exact_kwh=600, limit_kwh=500)
    assert r["commitment_hash"] is None and r["tx_hash"] is None

# ---------- Agent complet (boucle du Policy Gate) ----------

BASE = {"text": "pompa 18:00", "node_code": NODE, "microgrid": "Kebili"}


def test_agent_replans_when_pump_too_heavy():
    r = run_agent({**BASE, "pump_kw": 80})
    nodes = [t["node"] for t in r["trace"]]
    assert "replan" in nodes
    assert r["tx_hash"] is not None
    assert r["confidence"] == 0.8


def test_agent_alerts_auditor_when_feeder_saturated():
    r = run_agent({**BASE, "feeder_load_pct": 95})
    assert r["tx_hash"] is None
    assert r["final_recommendation"].startswith("REFUSED")
    assert r["confidence"] == 0.0
# ---------- Parseur Darja : LLM avec repli sur les rÃ¨gles (sans rÃ©seau) ----------

def test_parser_uses_llm_answer_when_valid(monkeypatch):
    monkeypatch.setattr(skills_module, "chat_json", lambda system, user: {"device": "pump", "requested_start": "18:00"})
    r = DarjaIntentParserSkill().execute("nheb nchaghel el pompa ala 6 el achiya", NODE)
    assert r["parser"] == "llm"
    assert r["requested_start"] == "18:00"


def test_parser_falls_back_when_llm_unavailable(monkeypatch):
    monkeypatch.setattr(skills_module, "chat_json", lambda system, user: None)
    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE)
    assert r["parser"] == "rules"
    assert r["requested_start"] == "18:00"


def test_parser_rejects_invalid_llm_answer(monkeypatch):
    monkeypatch.setattr(skills_module, "chat_json", lambda system, user: {"device": "pump", "requested_start": "25:99"})
    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE)
    assert r["parser"] == "rules"
    assert r["requested_start"] == "18:00"

# ---------- Skill 4 : IrradianceAndLoadForecasterSkill ----------

def test_forecaster_zero_at_night():
    r = IrradianceAndLoadForecasterSkill().execute(panel_kwp=60, hour="22:00")
    assert r["forecast_gen_kw"] == 0.0


def test_forecaster_peak_at_noon():
    r = IrradianceAndLoadForecasterSkill().execute(panel_kwp=60, hour="12:00")
    assert r["forecast_gen_kw"] == 48.0


def test_forecaster_cloud_factor_reduces_output():
    s = IrradianceAndLoadForecasterSkill()
    clear = s.execute(panel_kwp=60, hour="11:00", cloud_factor=1.0)["forecast_gen_kw"]
    cloudy = s.execute(panel_kwp=60, hour="11:00", cloud_factor=0.5)["forecast_gen_kw"]
    assert cloudy < clear
    assert abs(cloudy * 2 - clear) < 0.2


def test_agent_runs_forecast_node_and_respects_payload_value():
    r = run_agent({**BASE, "pump_kw": 40, "forecast_gen_kw": 10})
    nodes = [t["node"] for t in r["trace"]]
    assert "forecast" in nodes
    assert "replan" in nodes  # 40 kW avec seulement 10 kW de solaire : refus puis re-plan

def test_agent_returns_witness_and_keeps_public_decision_clean():
    import json
    r = run_agent({**BASE})
    assert len(r["salt"]) == 32
    assert r["private_witness"]["node_id"] == NODE
    assert r["private_witness"]["exact_kwh"] == 60   # 15 kW x 4 h
    assert NODE not in json.dumps(r["mcp_decision"])
    assert "exact_kwh" not in r["mcp_decision"]

def test_policy_resource_exposes_capacity_and_limit():
    p = get_feeder_policy("FEEDER-KEB-01")
    assert p["capacity_kw"] == 100.0
    assert p["overload_limit_pct"] == 92.0


def test_agent_scores_feeder_load_pct(monkeypatch):
    import agent.scoring as scoring

    seen = {}

    def fake_score(node_code, metric, value):
        seen["metric"] = metric
        return {"score": 1.0, "severity": "CRITICAL", "forecast_24h": 0.0}, "test"

    monkeypatch.setattr(scoring, "score", fake_score)
    run_agent({**BASE})
    assert seen["metric"] == "FEEDER_LOAD_PCT"


def test_stub_thresholds_follow_d4():
    from agent.ml_stub import score_reading as stub

    assert stub("N", "FEEDER_LOAD_PCT", 92.0)["severity"] == "LOW"
    assert stub("N", "FEEDER_LOAD_PCT", 93.0)["severity"] == "CRITICAL"
    assert stub("N", "FEEDER_LOAD_PCT", 86.0)["severity"] == "LOW"


def test_scoring_uses_stub_when_forced():
    import agent.scoring as scoring

    r, source = scoring.score(NODE, "FEEDER_LOAD_PCT", 95.0)
    assert source == "stub"
    assert r["severity"] == "CRITICAL"


def test_scoring_uses_real_function_when_available(monkeypatch):
    import agent.scoring as scoring

    monkeypatch.setenv("SCORING_BACKEND", "auto")
    monkeypatch.setattr(
        scoring, "_load_real", lambda: (lambda n, m, v: {"score": 0.5, "severity": "LOW", "forecast_24h": 0.0})
    )
    r, source = scoring.score(NODE, "FEEDER_LOAD_PCT", 95.0)
    assert source == "ml_anomaly"
    assert r["score"] == 0.5


def test_scoring_falls_back_to_stub_when_real_function_is_unavailable(monkeypatch):
    import agent.scoring as scoring

    def unavailable():
        raise ImportError("no Django here")

    monkeypatch.setenv("SCORING_BACKEND", "auto")
    monkeypatch.setattr(scoring, "_load_real", unavailable)
    r, source = scoring.score(NODE, "FEEDER_LOAD_PCT", 95.0)
    assert source == "stub"
    assert r["severity"] == "CRITICAL"

def test_zk_uses_mock_ledger_by_default():
    r = ZKGreenEnergyOriginProverSkill().execute(NODE, True, exact_kwh=60, limit_kwh=500)
    assert r["ledger"] == "mock"


def test_ledger_chain_mode_calls_anchor_settlement_and_adds_0x(monkeypatch):
    import sys
    import types

    calls = {}

    def fake_anchor(commitment_hash, governorate, thread_id, allocated, max_quota):
        calls["args"] = (commitment_hash, governorate, thread_id, allocated, max_quota)
        return {"tx_hash": "ab" * 32, "block_number": 7}

    fake = types.ModuleType("contracts.web3_zk_client")
    fake.anchor_settlement = fake_anchor
    monkeypatch.setitem(sys.modules, "contracts", types.ModuleType("contracts"))
    monkeypatch.setitem(sys.modules, "contracts.web3_zk_client", fake)
    monkeypatch.setenv("LEDGER_BACKEND", "chain")

    r = ledger.anchor("0x" + "11" * 32, "Kebili", "t-1", 60, 500)
    assert r == {
        "tx_hash": "0x" + "ab" * 32,
        "block_number": 7,
        "mode": "chain",
        "network_name": "Foundry-Anvil-Local",
    }
    assert calls["args"] == ("0x" + "11" * 32, "Kebili", "t-1", 60, 500)


def test_agent_survives_ledger_failure(monkeypatch):
    import agent.ledger as ledger_module

    def broken(*args, **kwargs):
        raise ConnectionError("Anvil is down")

    monkeypatch.setattr(ledger_module, "anchor", broken)
    r = run_agent({**BASE})
    assert r["tx_hash"] is None
    assert any("ledger error" in t["output"] for t in r["trace"])
def test_agent_result_flags_mock_ledger():
    r = run_agent({**BASE})
    assert r["mock"] is True
    assert "network_name" not in r


def test_agent_result_has_network_name_in_chain_mode(monkeypatch):
    import agent.ledger as ledger_module

    monkeypatch.setattr(
        ledger_module,
        "anchor",
        lambda *a, **k: {
            "tx_hash": "0x" + "ab" * 32,
            "block_number": 7,
            "mode": "chain",
            "network_name": "Foundry-Anvil-Local",
        },
    )
    r = run_agent({**BASE})
    assert r["mock"] is False
    assert r["network_name"] == "Foundry-Anvil-Local"

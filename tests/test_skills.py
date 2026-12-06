
import agent.skills.tunisovereign_skills as skills_module
from agent.langgraph_agent import run_agent

from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    IrradianceAndLoadForecasterSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill,
)

NODE = "KEB-PUMP-01"
INTENT_18H = {
    "requested_start": "18:00",
    "node_code": NODE,
    "microgrid": "Kebili",
}


# ---------- Skill 1: DarjaIntentParserSkill ----------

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


# ---------- Skill 2: PumpPeakShavingOptimizerSkill ----------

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
    intent = {
        "requested_start": "11:00",
        "node_code": NODE,
        "microgrid": "Kebili",
    }
    r = PumpPeakShavingOptimizerSkill().execute(
        intent, base_load_pct=60.0, extra_kw=10
    )
    assert r["pump_shift"]["from"] == r["pump_shift"]["to"] == "11:00"
    assert r["within_limit"] is True


def test_optimizer_carbon_credits():
    r = PumpPeakShavingOptimizerSkill().execute(INTENT_18H, extra_kw=40)
    assert r["carbon_credits_kg"] == 45.0


# ---------- Skill 3: ZKGreenEnergyOriginProverSkill ----------

def mock_anchor_settlement(**kwargs):
    return {
        "commitment_hash": kwargs["commitment_hash"],
        "tx_hash": "0x" + "a" * 64,
        "block_number": 12,
    }


def test_zk_no_commitment_when_over_limit():
    r = ZKGreenEnergyOriginProverSkill().execute(
        NODE, False, "Kebili", "test-thread", 80, 92
    )

    assert r["commitment_hash"] is None
    assert r["tx_hash"] is None
    assert r["block_number"] is None
    assert r["salt"] is None
    assert r["private_witness"] is None


def test_zk_hash_format(monkeypatch):
    monkeypatch.setattr(
        skills_module, "anchor_settlement", mock_anchor_settlement
    )

    r = ZKGreenEnergyOriginProverSkill().execute(
        NODE, True, "Kebili", "test-thread", 80, 92
    )

    assert r["commitment_hash"].startswith("0x")
    assert len(r["commitment_hash"]) == 66
    assert len(r["tx_hash"]) == 66
    assert r["block_number"] == 12


def test_zk_commitment_is_verifiable_and_binding(monkeypatch):
    monkeypatch.setattr(
        skills_module, "anchor_settlement", mock_anchor_settlement
    )

    r = ZKGreenEnergyOriginProverSkill().execute(
        NODE, True, "Kebili", "test-thread", 80, 92
    )

    expected = skills_module.make_commitment(
        r["private_witness"], r["salt"]
    )
    assert expected == r["commitment_hash"]

    changed_witness = {
        **r["private_witness"],
        "exact_kwh": 81,
    }

    changed_commitment = skills_module.make_commitment(
        changed_witness, r["salt"]
    )
    assert changed_commitment != r["commitment_hash"]


def test_zk_salt_makes_commitments_unique(monkeypatch):
    monkeypatch.setattr(
        skills_module, "anchor_settlement", mock_anchor_settlement
    )

    skill = ZKGreenEnergyOriginProverSkill()

    a = skill.execute(NODE, True, "Kebili", "thread-a", 80, 92)
    b = skill.execute(NODE, True, "Kebili", "thread-b", 80, 92)

    assert a["commitment_hash"] != b["commitment_hash"]


def test_zk_rejects_allocation_above_quota():
    skill = ZKGreenEnergyOriginProverSkill()

    try:
        skill.execute(NODE, True, "Kebili", "test-thread", 99, 92)
    except ValueError:
        pass
    else:
        raise AssertionError("Allocation above quota should be rejected")


# ---------- Complete agent: Policy Gate ----------

BASE = {
    "text": "pompa 18:00",
    "node_code": NODE,
    "microgrid": "Kebili",
}


def test_agent_replans_when_pump_too_heavy():
    r = run_agent({**BASE, "pump_kw": 80})

    nodes = [t["node"] for t in r["trace"]]
    zk_trace = next(t for t in r["trace"] if t["node"] == "zk_prover")

    assert "replan" in nodes
    assert r["tx_hash"] is None
    assert "kWh allocation or quota missing" in zk_trace["output"]
    assert r["confidence"] == 0.8


def test_agent_alerts_auditor_when_feeder_saturated():
    r = run_agent({**BASE, "feeder_load_pct": 95})

    assert r["tx_hash"] is None
    assert r["final_recommendation"].startswith("REFUSED")
    assert r["confidence"] == 0.0


# ---------- Darja parser: LLM fallback ----------

def test_parser_uses_llm_answer_when_valid(monkeypatch):
    monkeypatch.setattr(
        skills_module,
        "chat_json",
        lambda system, user: {
            "device": "pump",
            "requested_start": "18:00",
        },
    )

    r = DarjaIntentParserSkill().execute(
        "nheb nchaghel el pompa ala 6 el achiya", NODE
    )

    assert r["parser"] == "llm"
    assert r["requested_start"] == "18:00"


def test_parser_falls_back_when_llm_unavailable(monkeypatch):
    monkeypatch.setattr(
        skills_module, "chat_json", lambda system, user: None
    )

    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE)

    assert r["parser"] == "rules"
    assert r["requested_start"] == "18:00"


def test_parser_rejects_invalid_llm_answer(monkeypatch):
    monkeypatch.setattr(
        skills_module,
        "chat_json",
        lambda system, user: {
            "device": "pump",
            "requested_start": "25:99",
        },
    )

    r = DarjaIntentParserSkill().execute("pompa 18:00", NODE)

    assert r["parser"] == "rules"
    assert r["requested_start"] == "18:00"


# ---------- Skill 4: IrradianceAndLoadForecasterSkill ----------

def test_forecaster_zero_at_night():
    r = IrradianceAndLoadForecasterSkill().execute(
        panel_kwp=60, hour="22:00"
    )
    assert r["forecast_gen_kw"] == 0.0


def test_forecaster_peak_at_noon():
    r = IrradianceAndLoadForecasterSkill().execute(
        panel_kwp=60, hour="12:00"
    )
    assert r["forecast_gen_kw"] == 48.0


def test_forecaster_cloud_factor_reduces_output():
    skill = IrradianceAndLoadForecasterSkill()

    clear = skill.execute(
        panel_kwp=60, hour="11:00", cloud_factor=1.0
    )["forecast_gen_kw"]

    cloudy = skill.execute(
        panel_kwp=60, hour="11:00", cloud_factor=0.5
    )["forecast_gen_kw"]

    assert cloudy < clear
    assert abs(cloudy * 2 - clear) < 0.2


def test_agent_runs_forecast_node_and_respects_payload_value():
    r = run_agent({
        **BASE,
        "pump_kw": 40,
        "forecast_gen_kw": 10,
    })

    nodes = [t["node"] for t in r["trace"]]

    assert "forecast" in nodes
    assert "replan" in nodes

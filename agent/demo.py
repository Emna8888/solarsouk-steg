"""Démo de l'agent. Exemples (depuis la racine du projet) :
    python -m agent.demo --all
    python -m agent.demo --pump-kw 80 --trace
    python -m agent.demo --feeder-load 95
    python -m agent.demo --text "nheb nchaghel el pompa ala 6 el achiya"
    python -m agent.demo --rules --text "pompa 18:00"

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
import argparse
import logging
import os

SHOW_TRACE = False


def show(title: str, payload: dict) -> None:
    from agent.langgraph_agent import run_agent

    r = run_agent(payload)
    d = r["mcp_decision"]
    print(f"\n=== {title} ===")
    print("parser     :", r["parsed_intent"].get("parser"))
    print("intent     :", r["parsed_intent"]["device"], r["parsed_intent"]["requested_start"])
    print("noeuds     :", " -> ".join(t["node"] for t in r["trace"]))
    print(
        "feeder     :",
        f"{d['feeder_load_before_pct']}% -> {d['feeder_load_after_pct']}% "
        f"(limite 92%) within_limit={d['within_limit']}",
    )
    print("anomalie   :", r["anomaly_status"], "| confiance:", r["confidence"])
    print("reco       :", r["final_recommendation"])
    print("commitment :", r["commitment_hash"])
    print("tx_hash    :", r["tx_hash"])
    if SHOW_TRACE:
        print("trace      :")
        for t in r["trace"]:
            print(f"    {t['node']:<14} {t['output']}")


def main() -> None:
    global SHOW_TRACE
    ap = argparse.ArgumentParser(description="Démo de l'agent SolarSouk")
    ap.add_argument("--text", default="pompa 18:00")
    ap.add_argument("--node", default="KEB-PUMP-01")
    ap.add_argument("--microgrid", default="Kebili")
    ap.add_argument("--pump-kw", type=float)
    ap.add_argument("--feeder-load", type=float)
    ap.add_argument("--forecast-gen", type=float)
    ap.add_argument("--cloud", type=float)
    ap.add_argument("--rules", action="store_true", help="parseur par règles, sans appel au LLM")
    ap.add_argument("--trace", action="store_true", help="affiche le détail de chaque nœud")
    ap.add_argument("--all", action="store_true", help="lance les 4 scénarios de référence")
    args = ap.parse_args()
    SHOW_TRACE = args.trace

    if args.rules:
        os.environ["LLM_BACKEND"] = "rules"
    logging.getLogger("httpx").setLevel(logging.WARNING)  # pas de lignes HTTP dans la démo
    os.environ.setdefault("SCORING_BACKEND", "stub")  # démo hors Django

    base = {"text": args.text, "node_code": args.node, "microgrid": args.microgrid}
    if args.pump_kw is not None:
        base["pump_kw"] = args.pump_kw
    if args.feeder_load is not None:
        base["feeder_load_pct"] = args.feeder_load
    if args.forecast_gen is not None:
        base["forecast_gen_kw"] = args.forecast_gen
    if args.cloud is not None:
        base["cloud_factor"] = args.cloud

    if args.all:
        scenarios = [
            ("1. Cas normal : pompa 18:00", {}),
            ("2. Pompe de 80 kW : refus puis re-plan", {"pump_kw": 80}),
            ("3. Feeder déjà à 95 % : alerte à l'auditeur", {"feeder_load_pct": 95}),
            ("4. Darija : 6 el achiya", {"text": "ya khouya nheb nchaghel el pompa ala 6 el achiya"}),
        ]
        for title, extra in scenarios:
            show(title, {**base, **extra})
    else:
        show("Scénario personnalisé", base)


if __name__ == "__main__":
    main()

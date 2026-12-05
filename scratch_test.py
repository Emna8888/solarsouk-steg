from agent.langgraph_agent import run_agent

base = {"text": "pompa 18:00", "node_code": "KEB-PUMP-01", "microgrid": "Kebili"}
cases = {
    "normal": {},
    "pompe 80 kW": {"pump_kw": 80},
    "feeder deja a 95%": {"feeder_load_pct": 95},
    "deja dans la fenetre (60%)": {"text": "pompa 11:00", "feeder_load_pct": 60, "pump_kw": 10},
}
for name, extra in cases.items():
    r = run_agent({**base, **extra})
    print(name)
    print("  noeuds    :", [t["node"] for t in r["trace"]])
    print("  anomalie  :", r["anomaly_status"], "| confiance:", r["confidence"])
    print("  reco      :", r["final_recommendation"])
    print("  tx_hash   :", r["tx_hash"])
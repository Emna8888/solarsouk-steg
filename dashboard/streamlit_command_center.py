"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""


import os
import sys

import pandas as pd
import requests
import streamlit as st

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from backend.tunisovereign_core.ml_anomaly import (
    TunisianTelemetryAnomalyEngine,
)


API_BASE_URL = os.getenv(
    "BACKEND_API_URL",
    "http://backend:8000",
).rstrip("/")

LOGIN_URL = f"{API_BASE_URL}/api/auth/login/"
REFRESH_URL = f"{API_BASE_URL}/api/auth/refresh/"
AGENT_URL = f"{API_BASE_URL}/api/v1/darja-intent/"
RECEIPTS_URL = f"{API_BASE_URL}/api/v1/zk-receipts/"

st.set_page_config(
    page_title="SolarSouk-STEG Command Center",
    layout="wide",
)


# =========================================================
# AUTHENTICATION HELPERS
# =========================================================

def clear_session():
    for key in ("access_token", "refresh_token", "user_role"):
        st.session_state.pop(key, None)


def refresh_access_token():
    refresh_token = st.session_state.get("refresh_token")

    if not refresh_token:
        return False

    try:
        response = requests.post(
            REFRESH_URL,
            json={"refresh": refresh_token},
            timeout=15,
        )

        if response.status_code != 200:
            clear_session()
            return False

        st.session_state["access_token"] = response.json()["access"]
        return True

    except requests.RequestException:
        return False


def get_authenticated_headers():
    return {
        "Authorization": (
            f"Bearer {st.session_state['access_token']}"
        ),
        "Content-Type": "application/json",
    }


# =========================================================
# AGENT API
# =========================================================

def run_agent_via_api(payload):
    headers = get_authenticated_headers()

    response = requests.post(
        AGENT_URL,
        json=payload,
        headers=headers,
        timeout=60,
    )

    if response.status_code == 401:
        if not refresh_access_token():
            raise RuntimeError(
                "Your session expired. Please log in again."
            )

        headers = get_authenticated_headers()

        response = requests.post(
            AGENT_URL,
            json=payload,
            headers=headers,
            timeout=60,
        )

    if not response.ok:
        try:
            details = response.json()
        except ValueError:
            details = response.text

        raise RuntimeError(
            f"API error {response.status_code}: {details}"
        )

    return response.json()


# =========================================================
# BLOCKCHAIN RECEIPT API
# =========================================================

def get_receipts_from_api():
    headers = get_authenticated_headers()

    response = requests.get(
        RECEIPTS_URL,
        headers=headers,
        timeout=20,
    )

    if response.status_code == 401:
        if not refresh_access_token():
            raise RuntimeError(
                "Your session expired. Please log in again."
            )

        headers = get_authenticated_headers()

        response = requests.get(
            RECEIPTS_URL,
            headers=headers,
            timeout=20,
        )

    if response.status_code == 403:
        return None

    if not response.ok:
        raise RuntimeError(
            f"Receipt API error {response.status_code}: "
            f"{response.text}"
        )

    data = response.json()

    return data.get("results", [])


def find_receipt_for_execution(execution_id, receipts):
    if receipts is None:
        return None

    for receipt in receipts:
        if str(receipt.get("agent_execution")) == str(execution_id):
            return receipt

    return None


# =========================================================
# DASHBOARD HEADER
# =========================================================

st.title("SolarSouk-STEG | Command Center")

st.caption(
    "Agrivoltaic energy monitoring, anomaly detection "
    "and blockchain settlement"
)

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "Target governorates",
    "4",
    "Tozeur, Kebili, Tataouine, Sfax",
)
col2.metric("Telemetry", "gRPC", "Ingestion service")
col3.metric("Anomaly detection", "IsolationForest", "Rolling Z-score")
col4.metric("Trust layer", "Anvil", "Solidity settlement")

st.divider()


# =========================================================
# LOGIN
# =========================================================

if not st.session_state.get("access_token"):

    st.subheader("Login")

    with st.form("login_form"):

        username = st.text_input(
            "Username",
            value=os.getenv("DASHBOARD_USER", ""),
        )

        password = st.text_input(
            "Password",
            value=os.getenv("DASHBOARD_PASSWORD", ""),
            type="password",
        )

        login_submitted = st.form_submit_button("Login")

    if login_submitted:

        try:
            response = requests.post(
                LOGIN_URL,
                json={
                    "username": username,
                    "password": password,
                },
                timeout=15,
            )

            if response.ok:
                data = response.json()

                st.session_state["access_token"] = data["access"]
                st.session_state["refresh_token"] = data.get("refresh")
                st.session_state["user_role"] = data.get(
                    "role",
                    "Unknown",
                )

                st.success("Login successful.")
                st.rerun()

            else:
                st.error(f"Login failed: {response.text}")

        except requests.RequestException as exc:
            st.error(f"Could not reach Django: {exc}")


# =========================================================
# AUTHENTICATED DASHBOARD
# =========================================================

else:

    st.sidebar.success(
        f"Connected role: {st.session_state.get('user_role', 'Unknown')}"
    )

    if st.sidebar.button("Logout"):
        clear_session()
        st.rerun()

    # -----------------------------------------------------
    # 1. SOLAR ENERGY AGENT SIMULATION
    # -----------------------------------------------------

    st.subheader("1. Solar energy agent simulation")

    col1, col2 = st.columns(2)

    darja_text = col1.text_input(
        "Energy request",
        "Production solaire habtet, nhebou naamlou verification lel allocation",
    )

    governorate = st.selectbox(
        "Governorate",
        ["Tozeur Solar Co-op", "Kebili Solar Co-op", "Tataouine Solar Co-op", "Sfax Solar Co-op"],
    )

    nodes_by_microgrid = {
        "Tozeur Solar Co-op": ["TOZ-FARM-01", "TOZ-SME-01", "TOZ-PUMP-01"],
        "Kebili Solar Co-op": ["KEB-FARM-01", "KEB-SME-01", "KEB-PUMP-01"],
        "Tataouine Solar Co-op": ["TAT-FARM-01", "TAT-SME-01", "TAT-PUMP-01"],
        "Sfax Solar Co-op": ["SFX-FARM-01", "SFX-SME-01", "SFX-PUMP-01"],
    }

    node_code = col2.selectbox(
        "Solar node identifier",
        nodes_by_microgrid[governorate],
    )

    with st.form("solar_agent_form"):
        feeder_load = st.slider(
            "Feeder load (%)",
            0.0,
            120.0,
            80.0,
        )

        pump_kw = st.slider(
            "Pump power (kW)",
            0.0,
            100.0,
            15.0,
        )

        forecast_gen = st.slider(
            "Forecast solar generation (kW)",
            0.0,
            500.0,
            120.0,
        )

        pump_hours = st.slider(
            "Pump operating hours",
            0.0,
            24.0,
            6.0,
        )

        with st.expander("Additional telemetry context"):

            st.caption(
                "These values provide additional simulation context. "
                "They are not included in the current Darja API request."
            )

            col1, col2, col3 = st.columns(3)

            moisture = col1.slider(
                "Soil moisture (%)",
                15.0,
                80.0,
                28.4,
            )

            temp_c = col2.slider(
                "Ambient temperature (°C)",
                2.0,
                45.0,
                37.2,
            )

            flow = col3.slider(
                "Irrigation flow (L/min)",
                20.0,
                240.0,
                182.0,
            )

        submitted = st.form_submit_button("Run agent workflow")

    if submitted:

        payload = {
            "text": darja_text,
            "node_code": node_code,
            "microgrid": governorate,
            "trigger_source": "Darja_Voice",
            "feeder_load_pct": feeder_load,
            "pump_kw": pump_kw,
            "forecast_gen_kw": forecast_gen,
        }

        try:
            with st.spinner("Running the agent workflow..."):
                result = run_agent_via_api(payload)

            st.success(
                result.get(
                    "final_recommendation",
                    "Agent completed.",
                )
            )

            execution_id = result.get("execution_id")

            st.write("Execution ID:", execution_id)

            col1, col2, col3 = st.columns(3)

            with col1:
                st.write("Parsed intent")
                st.json(result.get("parsed_intent", {}))

            with col2:
                st.write("MCP decision")
                st.json(result.get("mcp_decision", {}))

            with col3:
                st.write("Blockchain receipt")

                try:
                    receipts = get_receipts_from_api()

                    if receipts is None:
                        st.warning(
                            "Your account cannot access receipt history."
                        )

                    else:
                        receipt = find_receipt_for_execution(
                            execution_id,
                            receipts,
                        )

                        if receipt:

                            st.json({
                                "network_name": receipt.get(
                                    "network_name"
                                ),
                                "commitment_hash": receipt.get(
                                    "zk_commitment_hash"
                                ),
                                "tx_hash": receipt.get("tx_hash"),
                                "block_number": receipt.get(
                                    "block_number"
                                ),
                                "verified_on_chain": receipt.get(
                                    "is_verified_on_chain"
                                ),
                            })

                            if receipt.get("is_verified_on_chain"):
                                st.success(
                                    "Receipt verified on chain."
                                )
                            else:
                                st.warning(
                                    "Receipt not yet verified."
                                )

                        else:
                            st.warning(
                                "No stored receipt found for this execution."
                            )

                except Exception as exc:
                    st.error(
                        f"Could not retrieve blockchain receipt: {exc}"
                    )

            col1, col2 = st.columns(2)

            col1.metric(
                "Anomaly status",
                result.get("anomaly_status", "Unknown"),
            )

            col2.metric(
                "Agent confidence",
                result.get("confidence", 0.0),
            )

            st.subheader("Agent execution trace")
            st.json(result.get("trace", []))

        except Exception as exc:
            st.error(f"Agent workflow failed: {exc}")

    # -----------------------------------------------------
    # 2. BLOCKCHAIN RECEIPT HISTORY
    # -----------------------------------------------------

    st.divider()

    st.subheader("2. Blockchain receipt history")

    if st.button("Refresh receipt history"):

        try:
            receipts = get_receipts_from_api()

            if receipts is None:
                st.warning(
                    "Your role cannot access receipt history."
                )

            elif receipts:

                safe_receipts = [
                    {
                        "Receipt ID": item.get("id"),
                        "Execution ID": item.get("agent_execution"),
                        "Network": item.get("network_name"),
                        "Block": item.get("block_number"),
                        "Transaction": item.get("tx_hash"),
                        "Commitment": item.get(
                            "zk_commitment_hash"
                        ),
                        "Verified": item.get(
                            "is_verified_on_chain"
                        ),
                    }
                    for item in receipts
                ]

                st.dataframe(
                    pd.DataFrame(safe_receipts),
                    width="stretch",
                )

            else:
                st.info("No blockchain receipts found.")

        except Exception as exc:
            st.error(f"Could not load receipt history: {exc}")


# =========================================================
# 3. ML BENCHMARK
# =========================================================

st.divider()

st.subheader("3. Anomaly detection benchmark")

st.caption(
    "Synthetic benchmark generated by the ML anomaly engine. "
    "These metrics are not live grid measurements."
)

try:
    engine = TunisianTelemetryAnomalyEngine()
    metrics = engine.fit_and_evaluate_synthetic_benchmark()

    st.dataframe(
        pd.DataFrame([metrics]),
        width="stretch",
    )

except Exception as exc:
    st.error(f"Benchmark failed: {exc}")


st.caption("SolarSouk-STEG | ISG Tunis | TuniSovereign-AI")

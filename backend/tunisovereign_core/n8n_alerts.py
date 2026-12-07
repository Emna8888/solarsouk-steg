"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import logging
import os

import requests

logger = logging.getLogger(__name__)


def send_critical_anomaly_alert(event):
    """
    Send a critical anomaly event to the SolarSouk n8n webhook.
    The notification must never interrupt the main Django process.
    """
    if event.severity != "CRITICAL":
        return False

    webhook_url = os.getenv("N8N_CRITICAL_WEBHOOK_URL") or os.getenv("N8N_WEBHOOK_URL")

    # Use the Docker hostname inside containers and localhost on Windows.
    if webhook_url and os.getenv("N8N_USE_LOCALHOST", "").lower() in {"1", "true", "yes"}:
        webhook_url = webhook_url.replace("n8n-boundary", "localhost")

    if not webhook_url:
        logger.warning("No n8n critical webhook URL is configured.")
        return False

    node = event.node
    microgrid = node.microgrid

    payload = {
        "event_type": "critical_anomaly",
        "anomaly_status": "CRITICAL",
        "node_code": node.node_code,
        "governorate": microgrid.governorate,
        "anomaly_type": event.anomaly_type,
        "severity": event.severity,
        "detected_at": event.detected_at.isoformat(),
        "forecasted_deficit_24h": event.forecasted_deficit_24h,
    }

    try:
        response = requests.post(
            webhook_url,
            json=payload,
            timeout=5,
        )
        response.raise_for_status()
        logger.info("Critical anomaly notification sent to n8n.")
        return True

    except requests.RequestException:
        logger.exception("Could not send critical anomaly notification.")
        return False

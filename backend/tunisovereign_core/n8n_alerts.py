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

    webhook_url = os.getenv("N8N_WEBHOOK_URL")

    if not webhook_url:
        logger.warning("N8N_WEBHOOK_URL is not configured.")
        return False

    node = event.node
    cooperative = node.coop

    payload = {
        "event_type": "critical_anomaly",
        "anomaly_status": "CRITICAL",
        "node_code": node.node_code,
        "governorate": cooperative.governorate,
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

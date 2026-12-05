"""Alert hook: a newly created CRITICAL anomaly triggers the n8n workflow (Ritej's helper).

It fires on ANY creation path (Amina's pipeline, REST, shell) because it listens to the model.
Note: bulk_create() does not send post_save, so create events with .create() or .save().
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import AnomalyAndForecastEvent

logger = logging.getLogger(__name__)


def _payload(event):
    return {
        "event_id": event.id,
        "node_code": event.node.node_code,
        "microgrid": event.node.microgrid.name,
        "anomaly_type": event.anomaly_type,
        "severity": event.severity,
        "score": event.isolation_forest_score,
        "forecast_24h": event.forecasted_deficit_24h,
        "detected_at": event.detected_at.isoformat(),
    }


def _send(event_id):
    try:
        from .n8n_alerts import notify_critical_anomaly  # Ritej's module (contract with Ritej)
        event = AnomalyAndForecastEvent.objects.select_related("node__microgrid").get(pk=event_id)
        notify_critical_anomaly(_payload(event))
    except Exception:  # an alert problem must never break the creation of the event
        logger.exception("n8n alert failed for anomaly event %s", event_id)


@receiver(post_save, sender=AnomalyAndForecastEvent)
def alert_on_critical(sender, instance, created, **kwargs):
    if created and instance.severity == AnomalyAndForecastEvent.Severity.CRITICAL:
        transaction.on_commit(lambda: _send(instance.pk))

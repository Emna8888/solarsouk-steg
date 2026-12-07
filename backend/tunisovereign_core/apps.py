"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.apps import AppConfig


class TunisovereignCoreConfig(AppConfig):
    name = "tunisovereign_core"

    def ready(self):
        from . import signals  # noqa: F401  (registers the signal handlers)

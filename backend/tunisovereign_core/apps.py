from django.apps import AppConfig


class TunisovereignCoreConfig(AppConfig):
    name = "tunisovereign_core"

    def ready(self):
        from . import signals  # noqa: F401  (registers the signal handlers)

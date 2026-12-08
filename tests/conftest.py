"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import os

# Tests sans réseau et sans base de données.
os.environ["LLM_BACKEND"] = "rules"
os.environ["SCORING_BACKEND"] = "stub"
os.environ["LEDGER_BACKEND"] = "mock"

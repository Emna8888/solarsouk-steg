import os

# Tests sans reseau : le parseur Darja utilise les regles.
os.environ["LLM_BACKEND"] = "rules"

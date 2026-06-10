"""Shared test setup — force offline simulation mode before app imports."""

import os

# Must be set before utils.kdb_client / utils.emailer read them at import time.
os.environ["SIMULATION_MODE"] = "true"
os.environ["EMAIL_MOCK"] = "true"

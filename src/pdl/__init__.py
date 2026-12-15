"""Personal Data Layer.

Offline by default: the model-download library is locked to offline mode before
anything imports it. Only `pdl models pull` lifts this, by re-running itself
with PDL_ALLOW_DOWNLOAD=1.
"""

import os

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
if os.environ.get("PDL_ALLOW_DOWNLOAD") != "1":
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

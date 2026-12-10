import importlib.util

import pytest

# Do not set MUJOCO_GL here: on Linux, loading OSMesa next to torch segfaults. Rendering
# tests run in a subprocess instead (see test_visuals.py).
HAS_SIM = importlib.util.find_spec("embr_local_sim") is not None
needs_sim = pytest.mark.skipif(not HAS_SIM, reason="embr_local_sim (EMBR-AutoBot MuJoCo sim) not installed")

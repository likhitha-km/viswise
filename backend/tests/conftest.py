import os
import sys
import tempfile
from pathlib import Path

# Isolate every test run in its own data folder before the app reads its settings.
_WORK = Path(tempfile.mkdtemp(prefix="viswise-tests-"))
os.environ["VISWISE_DATA_DIR"] = str(_WORK)
os.environ["VISWISE_DATABASE_URL"] = f"sqlite:///{_WORK / 'test.db'}"
os.environ["VISWISE_DEMO_SEED"] = "false"
os.environ["VISWISE_EMBEDDED_WORKER"] = "true"
os.environ["VISWISE_NEBIUS_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


import pytest  # noqa: E402


@pytest.fixture(autouse=True, scope="module")
def _fresh_rate_limits():
    """Each test module signs up its own team, so start every module with clean rate-limit windows."""
    from app.api.deps import limiter

    limiter.hits.clear()
    yield

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import gettempdir

from app.core.config import ROOT, Settings
from app.financial.store import DEFAULT_SNAPSHOT_PATH


def test_vercel_uses_temporary_cache_and_disables_persistence(monkeypatch, tmp_path):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("FINQUANT_DATA_DIR", str(tmp_path / "read-only-project"))
    monkeypatch.setenv("FINQUANT_PERSISTENCE_ENABLED", "true")
    config = Settings(_env_file=None)
    assert config.data_dir == Path(gettempdir()) / "finquant-ai"
    assert config.persistence_enabled is False
    assert not (tmp_path / "read-only-project").exists()


def test_local_storage_configuration_is_preserved(tmp_path):
    config = Settings(vercel=False, FINQUANT_DATA_DIR=tmp_path, FINQUANT_PERSISTENCE_ENABLED=True)
    assert config.data_dir == tmp_path
    assert config.persistence_enabled is True


def test_deployment_entrypoint_imports_without_pythonpath():
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["VERCEL"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from app.main import app; "
            "from fastapi.testclient import TestClient; "
            "print(json.dumps(TestClient(app).get('/api/health').json()))",
        ],
        cwd=ROOT / "backend",
        env=env,
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout)["persistence_enabled"] is False


def test_vercel_all_stores_in_memory_and_zero_repo_writes():
    """Run in a fresh subprocess with VERCEL=1 so lru_cache & Settings load cleanly as on Vercel."""
    snapshot_before = hashlib.sha256(DEFAULT_SNAPSHOT_PATH.read_bytes()).hexdigest()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "FINQUANT_REVIEW_API_KEY"}
    }
    env["VERCEL"] = "1"
    script = r"""
import json, pathlib, sqlite3
from pathlib import Path
from fastapi.testclient import TestClient

REPO_ROOT = Path.cwd().parent.resolve()
orig_mkdir = pathlib.Path.mkdir
orig_connect = sqlite3.connect

def guarded_mkdir(self, *args, **kwargs):
    if REPO_ROOT in self.resolve().parents or self.resolve() == REPO_ROOT:
        raise AssertionError(f"Unexpected mkdir under repo root on Vercel: {self}")
    return orig_mkdir(self, *args, **kwargs)

def guarded_connect(database, *args, **kwargs):
    db_path = Path(str(database)).resolve()
    if str(database) != ":memory:" and (REPO_ROOT in db_path.parents or db_path == REPO_ROOT):
        raise AssertionError(f"Unexpected sqlite3.connect under repo root on Vercel: {database}")
    return orig_connect(database, *args, **kwargs)

pathlib.Path.mkdir = guarded_mkdir
sqlite3.connect = guarded_connect

from app.main import app
from app.financial.api import get_fact_store
from app.forecast_integrity.api import get_forecast_store
from app.risk_intelligence.api import get_risk_store
from app.platform.api import get_report_store

assert get_fact_store().sqlite_path is None
assert get_forecast_store().path is None
assert get_risk_store().path is None
assert get_report_store().path is None

c = TestClient(app)
checks = {
    "/api/health": c.get("/api/health"),
    "/api/platform/status": c.get("/api/platform/status"),
    "/api/platform/runtime-capabilities": c.get("/api/platform/runtime-capabilities"),
    "/api/platform/dashboard/summary": c.get("/api/platform/dashboard/summary"),
    "/api/financial/review/queue?ticker=RELIANCE": c.get("/api/financial/review/queue?ticker=RELIANCE"),
    "/api/financial/facts/RELIANCE": c.get("/api/financial/facts/RELIANCE"),
    "/api/forecast/status": c.get("/api/forecast/status"),
    "/api/risk/status": c.get("/api/risk/status"),
}
for ep, r in checks.items():
    assert r.status_code == 200, f"{ep} returned {r.status_code}: {r.text}"

ps = checks["/api/platform/status"].json()
assert ps["persistence_enabled"] is False
assert ps["runtime_environment"] == "vercel_serverless"
assert ps["review_auth_mode"] == "disabled"

rc = checks["/api/platform/runtime-capabilities"].json()
assert rc["review_auth_mode"] == "disabled"
assert rc["persistence_enabled"] is False

dash = checks["/api/platform/dashboard/summary"].json()
assert dash["company_count"] == 7
assert all(co["overall_quality_score"] is None for co in dash["companies"])
by_t = {co["ticker"]: co for co in dash["companies"]}
assert by_t["RELIANCE"]["facts_extracted"] == 76
assert by_t["TCS"]["indicators"]["official_filings"] == "INACCESSIBLE"
assert by_t["TCS"]["indicators"]["financial_statements"] == "MISSING_DATA"

rq = checks["/api/financial/review/queue?ticker=RELIANCE"].json()
assert rq["auth_mode"] == "disabled"
assert rq["write_enabled"] is False
assert rq["total"] == 76

facts = checks["/api/financial/facts/RELIANCE"].json()
assert facts["total"] == 76

fs = checks["/api/forecast/status"].json()
assert fs["persistence_path_configured"] is False

# Anonymous POST review must be rejected with HTTP 503
sample_id = rq["items"][0]["fact_id"]
r_post = c.post(
    f"/api/financial/facts/{sample_id}/review",
    json={"action": "confirm", "reviewer_id": "anon", "reason": "should fail"},
)
assert r_post.status_code == 503, f"Expected 503, got {r_post.status_code}"
assert r_post.headers.get("X-FinQuant-Review-Mode") == "disabled"

# Report generation works in memory and explicitly notes non-persistence
r_rep = c.post("/api/platform/reports/generate", json={"ticker": "RELIANCE"})
assert r_rep.status_code == 200
rep = r_rep.json()
assert rep["sections"][6]["data"]["report_persisted"] is False
assert rep["sections"][7]["data"]["report_persisted"] is False
assert any("not" in w.lower() or "disabled" in w.lower() for w in rep["sections"][6]["warnings"])

print(json.dumps({"ok": True, "reliance_facts": facts["total"]}))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT / "backend",
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert json.loads(result.stdout.strip().splitlines()[-1])["reliance_facts"] == 76
    snapshot_after = hashlib.sha256(DEFAULT_SNAPSHOT_PATH.read_bytes()).hexdigest()
    assert snapshot_after == snapshot_before


def test_local_mode_still_uses_sqlite_paths():
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "VERCEL"}}
    script = r"""
import json
from app.financial.api import get_fact_store
from app.forecast_integrity.api import get_forecast_store
from app.risk_intelligence.api import get_risk_store
from app.platform.api import get_report_store

assert get_fact_store().sqlite_path is not None
assert get_forecast_store().path is not None
assert get_risk_store().path is not None
assert get_report_store().path is not None
print(json.dumps({"local_sqlite": True}))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT / "backend",
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert json.loads(result.stdout.strip().splitlines()[-1])["local_sqlite"] is True

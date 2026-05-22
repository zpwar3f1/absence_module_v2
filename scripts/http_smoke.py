"""In-process HTTP smoke test against the FastAPI gateway.

Runs the full lifecycle (report -> match -> assign -> notify) over HTTP
without binding a port — uses FastAPI's TestClient.
"""
from __future__ import annotations

import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# Wipe runtime so the test is reproducible
runtime = ROOT / "data" / "runtime"
if runtime.exists():
    shutil.rmtree(runtime)
runtime.mkdir(parents=True, exist_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

from absence_gateway.api import app  # noqa: E402


c = TestClient(app)

print("GET  /health         ->", c.get("/health").json())
print("GET  /teachers       ->", len(c.get("/teachers").json()), "teachers")

# Pick c03-w1 (English Reading, Carla Lopez)
r = c.post("/absences", json={
    "session_id": "c03-w1",
    "original_teacher_id": "t3",
    "reason": "HTTP smoke test",
})
print("POST /absences       ->", r.status_code, r.json()["status"])
absence_id = r.json()["id"]

m = c.post(f"/absences/{absence_id}/match").json()
print(f"POST /match          -> {m['strategy']}  candidate={m['candidate_teacher_id']}")

a = c.post(f"/absences/{absence_id}/assign", json={"proposal": m}).json()
print("POST /assign         ->", a["status"])

n = c.post(f"/absences/{absence_id}/notify").json()
print("POST /notify         ->", len(n["notification_ids"]), "drafts written to disk")

state = c.get(f"/absences/{absence_id}").json()
print("GET  /absences/{id}  -> status:", state["absence"]["status"],
       " attempts:", len(state["attempts"]))

# Confirm drafts actually hit disk
drafts = list((runtime / "drafts").glob("*.json"))
print(f"\nDraft files written: {len(drafts)} in data/runtime/drafts/")
for d in drafts:
    print(" ", d.name)

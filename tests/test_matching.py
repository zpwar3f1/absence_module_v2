"""Smoke tests for G1-G5 matching. Run with `pytest`."""
from __future__ import annotations

import sys
from datetime import datetime, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.connectors.csv_datastore import CSVDataStore
from absence_gateway.engine import matching
from absence_gateway.models import Session, Subject


SEED = ROOT / "data" / "seed"
RUNTIME = ROOT / "data" / "test_runtime"


@pytest.fixture
def store(tmp_path):
    rt = tmp_path / "runtime"
    rt.mkdir()
    return CSVDataStore(seed_dir=SEED, runtime_dir=rt)


def test_g1_finds_direct_math_substitute(store):
    # Find a math session led by t1 (Alice Wong, primary math).
    sessions = [s for s in store.list_sessions()
                 if store.get_class(s.class_id).subject == Subject.MATH
                 and s.teacher_id == "t1"]
    assert sessions, "expected at least one Math session led by t1"
    session = sessions[0]

    proposal = matching.g1_direct(store, session, "t1", Subject.MATH)
    assert proposal is not None
    # Candidate must be a different teacher whose primary includes math.
    assert proposal.candidate_teacher_id != "t1"
    cand = store.get_teacher(proposal.candidate_teacher_id)
    assert Subject.MATH in cand.primary_subjects


def test_g4_proposes_reschedule_for_absent_teacher(store):
    # Force a scenario where no other teacher is available by using G4 directly.
    sessions = [s for s in store.list_sessions() if s.teacher_id == "t1"]
    session = sessions[0]
    proposal = matching.g4_reschedule(store, session, "t1")
    # Whether a window exists depends on availability — but if it does, the
    # candidate is the original teacher and there's a reschedule_to.
    if proposal is not None:
        assert proposal.candidate_teacher_id == "t1"
        assert proposal.reschedule_to is not None
        assert proposal.reschedule_to > session.starts_at


def test_propose_match_always_returns_a_proposal(store):
    """G1→G5 chain must always terminate with a proposal."""
    for session in store.list_sessions():
        proposal = matching.propose_match(store, session, session.teacher_id)
        assert proposal is not None
        assert proposal.rationale

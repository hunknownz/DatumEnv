"""Unit tests for domain-independent `datumenv_core` primitives."""
from __future__ import annotations

import pytest

from datumenv_core import (
    CANARY_STRING,
    NotPublishable,
    UNSTAMPED,
    assert_publishable,
    audit,
    combined,
    degenerate,
    has_canary,
    hash_seed,
    item_score,
    multiplier,
    part_shas,
    parts_changed,
    provenance,
    semantic_python_bytes,
    stamp_canary,
    vintages,
)


def test_canary_stamp_and_detect() -> None:
    rec = {"case_id": "X-01", "text": "hello"}
    assert not has_canary(rec)
    stamped = stamp_canary(rec)
    assert stamped["_canary"] == CANARY_STRING
    assert has_canary(stamped)
    assert not has_canary(rec)


def test_semantic_fingerprint_ignores_comments_and_docstrings() -> None:
    src_a = '''
"""Module docstring v1."""
def score(x):
    """Function docstring."""
    # comment A
    return x * 2
'''
    src_b = '''
"""Changed docstring v2!"""
def score(x):
    """Completely different doc."""
    # comment B
    return x * 2
'''
    src_c = '''
def score(x):
    return x * 3
'''
    assert semantic_python_bytes(src_a) == semantic_python_bytes(src_b)
    assert semantic_python_bytes(src_a) != semantic_python_bytes(src_c)


def test_part_fingerprints_fail_closed() -> None:
    before = part_shas({"a": b"1", "b": b"2"})
    after = part_shas({"a": b"1", "b": b"3"})
    assert parts_changed(before, after, ["a", "b"]) == ["b"]
    # Missing key from before must fail closed as changed
    assert parts_changed(before, after, ["a", "missing"]) == ["missing"]
    assert len(combined({"a": b"1"})) == 16
    assert len(hash_seed(42)) == 64


def test_vintage_publish_gate_refuses_bad_batches() -> None:
    cur = "abcd1234abcd1234"
    clean = [
        {"case_id": "C1", "language": "zh", "judging_sha16": cur},
        {"case_id": "C2", "language": "zh", "judging_sha16": cur},
    ]
    assert_publishable(clean, cur, where="unit")
    assert not provenance(clean, cur)["stale"]

    # Empty batch fails
    with pytest.raises(NotPublishable, match="zero rows"):
        assert_publishable([], cur)

    # Unstamped fails
    unstamped = [{"case_id": "C1", "language": "zh"}]
    assert vintages(unstamped) == {UNSTAMPED: 1}
    with pytest.raises(NotPublishable, match="unstamped"):
        assert_publishable(unstamped, cur)

    # Stale fails
    stale = [{"case_id": "C1", "language": "zh", "judging_sha16": "0000000000000000"}]
    with pytest.raises(NotPublishable, match="stale"):
        assert_publishable(stale, cur)

    # Mixed languages fails
    mixed_lang = [
        {"case_id": "C1", "language": "zh", "judging_sha16": cur},
        {"case_id": "C2", "language": "en", "judging_sha16": cur},
    ]
    with pytest.raises(NotPublishable, match="mixed languages"):
        assert_publishable(mixed_lang, cur)

    # Judge crash fails (never treated as N/A or 0)
    crashed = [
        {"case_id": "C1", "language": "zh", "judging_sha16": cur, "judge_errors": ["dfm_judge:ValueError"]},
    ]
    with pytest.raises(NotPublishable, match="judge errors"):
        assert_publishable(crashed, cur)


def test_hard_gate_multiplier_and_item_score() -> None:
    # S = G * D * (1 + Q) / 2
    assert item_score(True, 0.8, 1.0) == 0.8
    assert item_score(True, 0.8, 0.5) == 0.6
    # Fatal hard gate zeroes even perfect D & Q
    assert item_score(False, 1.0, 1.0) == 0.0

    rows = [
        {"case_id": "C1", "hard_gate_failures": [], "overall": "SCORED"},
        {"case_id": "C2", "hard_gate_failures": ["premature_release"], "overall": "FAIL(gate)"},
        {"case_id": "C3", "overall": "SCORED"},  # ungraded -> unknown, NOT clean!
    ]
    res = multiplier(rows)
    assert res["n_units"] == 2
    assert res["n_gated_units"] == 1
    assert res["n_unknown"] == 1
    assert res["verified"] is False
    assert res["mult"] == 0.5


def test_ceilings_noise_floor_and_bootstrap() -> None:
    nf = audit.noise_floor({"m1": [0.80, 0.82, 0.81], "m2": [0.70, 0.71]})
    assert nf["usable"] is True
    assert nf["noise_floor"] == 0.02

    # Fewer than MIN_K repeats is unusable, never 0
    assert audit.noise_floor({"m1": [0.80, 0.82]})["usable"] is False

    pr = audit.pairwise_resolution({"m1": 0.90, "m2": 0.85, "m3": 0.84}, nf["noise_floor"])
    assert pr["resolved_adjacent"] == 1  # 0.05 >= 0.04 resolved; 0.01 < 0.04 unresolved

    rows = [
        {"solver": "always_release", "score": 0.30},
        {"solver": "model_a", "score": 0.85},
    ]
    deg = degenerate(rows, stub_solvers=["always_release"], dims=["score"], noise={"score": 0.02})
    assert deg["score"]["verdict"] == "ok"
    assert deg["score"]["margin"] == 0.55

    ci = audit.paired_bootstrap_ci({"m1": [1.0, 1.0, 0.5, 0.5], "m2": [0.0, 0.5, 0.0, 0.5]}, n_draws=500)
    assert ci["m1"]["ci_low"] <= ci["m1"]["mean"] <= ci["m1"]["ci_high"]
    assert ci["m1"]["mean"] > ci["m2"]["mean"]

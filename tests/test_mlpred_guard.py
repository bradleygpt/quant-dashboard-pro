"""The bake refuses to publish an empty mlpred.json (2026-12-17).

On 2026-12-16 a header-only universe_predictions CSV reached the bake, which wrote a
well-formed mlpred.json with "rows": [] - an empty Prolepsis table. bake.py cannot be imported
(it bakes at import), so the decision lives in bake/mlpred_guard.py and is tested here, and
the wiring in bake.py is pinned by reading its source.
"""
import os
import re

from bake.mlpred_guard import MLPRED_REFUSED_RC, mlpred_refusal

BAKE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bake", "bake.py")


def test_zero_rows_are_refused():
    msg = mlpred_refusal([], "universe_predictions_2026-11-30.csv")
    assert msg and "REFUSED" in msg and "universe_predictions_2026-11-30.csv" in msg
    assert mlpred_refusal(None, "x.csv")


def test_rows_pass():
    assert mlpred_refusal([{"ticker": "AAPL"}], "x.csv") is None


def test_refusal_exit_code_is_non_zero():
    assert MLPRED_REFUSED_RC != 0


def _src():
    with open(BAKE, encoding="utf-8") as f:
        return f.read()


def test_bake_checks_the_guard_before_writing_mlpred_json():
    src = _src()
    guard = src.index("_MLPRED_REFUSED = mlpred_refusal(_rows")
    write = src.index('open(f"{OUT}/mlpred.json", "w")')
    assert guard < write, "mlpred.json is written before the empty guard runs"
    # the write sits in the else-branch of the refusal
    between = src[guard:write]
    assert re.search(r"if _MLPRED_REFUSED:\s+log\(_MLPRED_REFUSED\)\s+else:", between), between


def test_bake_exits_non_zero_after_a_refusal():
    src = _src()
    tail = src[src.rindex('log("DONE")'):]
    assert "if _MLPRED_REFUSED:" in tail and "sys.exit(MLPRED_REFUSED_RC)" in tail


def test_guard_import_is_not_inside_a_try():
    """A missing guard must crash the bake, not be swallowed by the block's except."""
    src = _src()
    line = next(ln for ln in src.splitlines() if "from mlpred_guard import" in ln)
    assert not line.startswith((" ", "\t")), "guard import is indented (inside a try?)"

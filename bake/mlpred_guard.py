"""Refuse to publish an empty mlpred.json (2026-12-17).

On 2026-12-16 quant-historical's predict step wrote universe_predictions_2026-11-30.csv with
a header and zero rows and exited 0. The bake read the newest CSV and wrote a well-formed
mlpred.json with "rows": [] - an empty Prolepsis table that the next publish would have
shipped. The bake now refuses: it leaves the previous mlpred.json in place, finishes every
other output, and exits MLPRED_REFUSED_RC so Phase E stops before publish.

A CI bake has no quant-historical, finds no CSV, and skips mlpred.json entirely; that path
is unchanged and never refuses.
"""
from __future__ import annotations

MLPRED_REFUSED_RC = 3


def mlpred_refusal(rows, csv_name: str) -> str | None:
    """The refusal message when `rows` would publish an empty table, else None."""
    if not rows:
        return (f"mlpred.json REFUSED: {csv_name} produced 0 rows - the previous "
                f"mlpred.json is left in place and the bake exits {MLPRED_REFUSED_RC}")
    return None

"""Placement-prep leaderboard with peer percentile comparison."""
from __future__ import annotations

from typing import Dict, List


def compute_peer_comparison(user_id: str, scores: Dict[str, float]) -> Dict[str, object]:
    if not scores:
        return {"user_id": user_id, "rank": 0, "total": 0, "percentile": 0.0}
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    total = len(ranked)
    rank = next((idx + 1 for idx, (uid, _) in enumerate(ranked) if uid == user_id), total)
    percentile = round(((total - rank + 1) / total) * 100.0, 1)
    return {
        "user_id": user_id,
        "score": scores.get(user_id, 0.0),
        "rank": rank,
        "total": total,
        "percentile": percentile,
    }

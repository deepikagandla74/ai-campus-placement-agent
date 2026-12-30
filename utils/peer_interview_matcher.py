"""Peer-interview matching system pairing candidates with similar prep tracks."""
from __future__ import annotations

from typing import Dict, List


def match_peer_interviewers(
    candidates: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    by_track: Dict[str, List[str]] = {}
    for c in candidates:
        track = c.get("track", "sde").strip().lower()
        by_track.setdefault(track, []).append(c.get("user_id", ""))
    pairs: List[Dict[str, str]] = []
    for track, users in by_track.items():
        for i in range(0, len(users) - 1, 2):
            pairs.append({"track": track, "interviewer": users[i], "interviewee": users[i + 1]})
    return pairs

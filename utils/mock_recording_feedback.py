"""Mock-interview recording transcript feedback analyzer."""
from __future__ import annotations

from typing import Dict, List


FILLER_WORDS = ("um", "uh", "like", "basically", "actually")


def analyze_recording_transcript(transcript: str, duration_seconds: float) -> Dict[str, object]:
    words = transcript.split()
    lowered = [w.strip(".,!?").lower() for w in words]
    filler_count = sum(1 for w in lowered if w in FILLER_WORDS)
    wpm = round((len(words) / max(1.0, duration_seconds)) * 60.0, 1)
    tips: List[str] = []
    if wpm > 170:
        tips.append("Slow down slightly for clearer articulation.")
    if filler_count >= 5:
        tips.append("Pause briefly instead of using filler words.")
    return {"word_count": len(words), "wpm": wpm, "filler_count": filler_count, "tips": tips}

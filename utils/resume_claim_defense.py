"""Resume-claim defense question generator for interview verification practice."""
from __future__ import annotations

from typing import Dict, List


def generate_claim_defense_prompts(claim: str) -> Dict[str, object]:
    cleaned = claim.strip()
    questions: List[str] = [
        f"What was your specific individual contribution to: '{cleaned}'?",
        "How did you measure the outcome or impact mentioned in this bullet?",
        "What tradeoff or technical bottleneck did you encounter, and how did you resolve it?",
        "If you rebuilt this today, what would you change first?",
    ]
    return {"claim": cleaned, "verification_questions": questions}

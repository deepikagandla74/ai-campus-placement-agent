"""Real-time collaborative coding interview session state."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CodingInterviewRoom:
    room_id: str
    interviewer_id: str
    candidate_id: str
    code_buffer: str = ""
    revision: int = 0
    chat_log: List[Dict[str, str]] = field(default_factory=list)

    def apply_edit(self, new_code: str) -> int:
        self.code_buffer = new_code
        self.revision += 1
        return self.revision

    def post_message(self, sender_id: str, text: str) -> None:
        self.chat_log.append({"sender_id": sender_id, "text": text.strip()})

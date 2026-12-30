"""System-design practice module with Mermaid architecture diagram templates."""
from __future__ import annotations

from typing import Dict


TEMPLATES: Dict[str, str] = {
    "url_shortener": "flowchart LR\n  Client --> LB --> App --> Cache[(Redis)]\n  App --> DB[(Postgres)]",
    "chat_app": "flowchart LR\n  Client --> WS[WebSocket Gateway] --> Broker[(Queue)] --> Store[(Messages DB)]",
}


def get_architecture_template(system_name: str = "url_shortener") -> Dict[str, str]:
    key = system_name.strip().lower()
    return {"system": key, "mermaid": TEMPLATES.get(key, TEMPLATES["url_shortener"])}

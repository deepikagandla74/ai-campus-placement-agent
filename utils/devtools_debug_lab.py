"""DevTools debugging exercise catalog."""
from __future__ import annotations

from typing import Dict, List


def get_devtools_exercises() -> List[Dict[str, str]]:
    return [
        {"id": "network_404", "panel": "Network", "task": "Identify the failing API request and inspect its URL/method."},
        {"id": "layout_shift", "panel": "Elements", "task": "Check computed box dimensions and missing image height/width."},
        {"id": "slow_fn", "panel": "Performance", "task": "Record a trace and spot the longest main-thread task."},
    ]

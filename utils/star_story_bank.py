"""Behavioral-interview story bank with STAR framework tagging."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class StarStory:
    story_id: str
    title: str
    situation: str
    task: str
    action: str
    result: str
    tags: tuple[str, ...] = field(default_factory=tuple)


class StarStoryBank:
    def __init__(self) -> None:
        self._stories: Dict[str, StarStory] = {}

    def save(self, story: StarStory) -> None:
        self._stories[story.story_id] = story

    def filter_by_tag(self, tag: str) -> List[StarStory]:
        t = tag.strip().lower()
        return [s for s in self._stories.values() if t in {x.lower() for x in s.tags}]

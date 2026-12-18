from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings, get_settings
from app.llm import LLM
from app.tools import Toolbox


@dataclass
class Deps:
    llm: LLM
    tools: Toolbox = field(default_factory=Toolbox)
    settings: Settings = field(default_factory=get_settings)
    graph: Any = field(default=None, repr=False, compare=False)  # compiled once, then reused

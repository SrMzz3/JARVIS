from __future__ import annotations

from datetime import datetime
from typing import Callable

from openjarvis.jarvis_core.runtime import Runtime
from openjarvis.jarvis_core.tools.base import Runner, Tool, ToolResult
from openjarvis.jarvis_core.tools.calc import Calculate, TimeNow
from openjarvis.jarvis_core.tools.codebase import ReadOwnCode, SearchOwnCode
from openjarvis.jarvis_core.tools.convert import Convert
from openjarvis.jarvis_core.tools.files import FindFile, ListFiles
from openjarvis.jarvis_core.tools.launch import OpenFile, Present
from openjarvis.jarvis_core.tools.memory_tools import Recall, Remember

__all__ = ["Runner", "Tool", "ToolResult", "build_tools"]


def build_tools(
    runtime: Runtime,
    runner: Runner | None = None,
    clock: Callable[[], datetime] = datetime.now,
) -> dict[str, Tool]:
    runner = runner or Runner()
    roots = runtime.settings.allowed_dirs
    tools: list[Tool] = [
        Calculate(),
        TimeNow(clock),
        ListFiles(roots),
        FindFile(roots),
        SearchOwnCode(),
        ReadOwnCode(),
        OpenFile(runner),
        Present(runner),
        Convert(runner),
        Remember(runtime.knowledge),
        Recall(runtime.knowledge),
    ]
    return {tool.name: tool for tool in tools}

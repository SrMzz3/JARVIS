from __future__ import annotations

from openjarvis.jarvis_core.advisor import Advisor
from openjarvis.jarvis_core.core import Jarvis
from openjarvis.jarvis_core.providers import Ledger, Router, load_providers
from openjarvis.jarvis_core.runtime import Runtime


def build_router(runtime: Runtime) -> Router:
    loaded = load_providers(runtime.settings.home)
    return Router(loaded.providers, Ledger(runtime.db), loaded.limits)


def build_jarvis(runtime: Runtime) -> Jarvis:
    settings = runtime.settings
    advisor = Advisor(
        runtime,
        router=build_router(runtime),
        enabled=settings.consult_enabled,
        cross_check=settings.cross_check,
    )
    return Jarvis(runtime, advisor=advisor)

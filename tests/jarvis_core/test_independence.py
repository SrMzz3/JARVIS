import subprocess
import sys
import textwrap

BLOCKED = ["google", "googleapiclient", "google_auth_oauthlib", "openjarvis_rust",
           "datasets", "numpy", "torch", "posthog", "openai", "anthropic"]

SCRIPT = textwrap.dedent(
    """
    import importlib.abc, sys, tempfile, pathlib

    BLOCKED = {blocked!r}

    class Blocker(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name.split(".")[0] in BLOCKED:
                raise ImportError(f"blocked for test: {{name}}")

    sys.meta_path.insert(0, Blocker())

    from openjarvis.jarvis_core import load_settings, open_runtime
    from openjarvis.jarvis_core.assemble import build_jarvis
    from openjarvis.jarvis_core.core import Jarvis

    home = pathlib.Path(tempfile.mkdtemp()) / "jc"
    runtime = open_runtime(load_settings(home))
    runtime.knowledge.teach("funciona sem nuvem")
    assert runtime.knowledge.search("nuvem")
    assert Jarvis(runtime).handle("quanto é 2+3*4?").text == "2+3*4 = 14"
    assert Jarvis(runtime).handle("o que você sabe sobre nuvem?").kind == "done"
    offline = build_jarvis(runtime).handle("escreva um poema sobre o mar")
    assert offline.kind == "needs_assistance" and "nenhum provedor" in offline.text.lower()
    runtime.close()

    loaded = sorted(m for m in sys.modules if m.split(".")[0] in BLOCKED)
    assert not loaded, loaded
    print("OK")
    """
).format(blocked=BLOCKED)


def test_core_runs_without_google_rust_or_heavy_packages():
    result = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"

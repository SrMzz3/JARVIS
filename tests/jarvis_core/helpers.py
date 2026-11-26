from dataclasses import dataclass, field

from openjarvis.jarvis_core.tools import Runner


class FakeRunner(Runner):
    def __init__(self, programs=("xdg-open", "soffice", "ffmpeg", "convert", "pdftotext"), on_run=None):
        self.programs = set(programs)
        self.on_run = on_run
        self.spawned: list[list[str]] = []
        self.ran: list[list[str]] = []

    def which(self, program):
        return f"/usr/bin/{program}" if program in self.programs else None

    def run(self, argv, timeout):
        self.ran.append(list(argv))
        return self.on_run(argv) if self.on_run else (0, "")

    def spawn(self, argv):
        self.spawned.append(list(argv))


@dataclass
class Approver:
    answer: bool = True
    asked: list = field(default_factory=list)

    def approve(self, action, reason):
        self.asked.append(action)
        return self.answer


def produce(argv):
    from pathlib import Path

    if "--outdir" in argv:
        out, src = Path(argv[argv.index("--outdir") + 1]), Path(argv[-1])
        fmt = argv[argv.index("--convert-to") + 1].split(":")[0]
        (out / f"{src.stem}.{fmt}").write_text("convertido")
    else:
        Path(argv[-1]).write_text("convertido")
    return 0, ""


from openjarvis.jarvis_core.providers import Completion


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeProvider:
    def __init__(self, name, *script, model="modelo"):
        self.name, self.script, self.model, self.calls = name, list(script), model, []

    def complete(self, prompt):
        self.calls.append(prompt)
        step = self.script.pop(0) if self.script else f"resposta de {self.name}"
        if isinstance(step, Exception):
            raise step
        return Completion(step, self.model)

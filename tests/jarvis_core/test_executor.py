import pytest

from openjarvis.jarvis_core.executor import Executor
from openjarvis.jarvis_core.memory import StepSpec
from openjarvis.jarvis_core.permissions import Action, DenyAll, Risk
from openjarvis.jarvis_core.tools import ToolResult

from .helpers import Approver


class Crash(BaseException):
    pass


class Stub:
    def __init__(self, name, *results, risk=Risk.READ):
        self.name, self.results, self.risk, self.calls = name, list(results), risk, []

    def action(self, args):
        return Action(self.risk, self.name, tool=self.name)

    def run(self, args):
        self.calls.append(args)
        outcome = self.results.pop(0) if self.results else ToolResult(True, f"{self.name} ok")
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def make(runtime, *stubs, max_attempts=2):
    return Executor(runtime, {s.name: s for s in stubs}, max_attempts=max_attempts)


def new_task(runtime, *tools):
    return runtime.tasks.create("meta", [StepSpec(t, t) for t in tools])


def test_steps_run_in_order_and_task_is_done(make_runtime):
    rt, a, b = make_runtime(), Stub("a"), Stub("b")
    task = new_task(rt, "a", "b")
    outcome = make(rt, a, b).run(task.id)
    assert outcome.ok and outcome.message == "b ok"
    assert rt.tasks.require(task.id).status == "done"
    assert [s.status for s in rt.tasks.require(task.id).steps] == ["done", "done"]


def test_later_steps_receive_earlier_results(make_runtime):
    rt = make_runtime()
    first = Stub("a", ToolResult(True, "achei", {"path": "/x/y.odt"}))
    second = Stub("b")
    task = rt.tasks.create("meta", [
        StepSpec("a", "a"),
        StepSpec("b", "b", {"path": {"$step": 0, "key": "path"}, "target": "pdf"}),
    ])
    assert make(rt, first, second).run(task.id).ok
    assert second.calls == [{"path": "/x/y.odt", "target": "pdf"}]


def test_reference_to_a_missing_result_key_fails_the_task(make_runtime):
    rt, second = make_runtime(), Stub("b")
    task = rt.tasks.create("meta", [
        StepSpec("a", "a"), StepSpec("b", "b", {"path": {"$step": 0, "key": "path"}})])
    outcome = make(rt, Stub("a"), second).run(task.id)
    assert not outcome.ok and "não produziu" in outcome.message and second.calls == []


def test_retryable_failure_is_retried_once_then_succeeds(make_runtime):
    rt = make_runtime()
    flaky = Stub("a", ToolResult(False, "instável", retryable=True), ToolResult(True, "agora foi"))
    task = new_task(rt, "a")
    outcome = make(rt, flaky).run(task.id)
    assert outcome.ok and outcome.message == "agora foi"
    assert len(flaky.calls) == 2 and rt.tasks.require(task.id).steps[0].attempts == 2


def test_attempts_are_capped(make_runtime):
    rt = make_runtime()
    broken = Stub("a", *[ToolResult(False, "falhou", retryable=True)] * 5)
    outcome = make(rt, broken, max_attempts=3).run(new_task(rt, "a").id)
    assert not outcome.ok and len(broken.calls) == 3
    assert outcome.task.status == "failed" and outcome.task.error == "falhou"


def test_non_retryable_failure_stops_immediately_and_skips_later_steps(make_runtime):
    rt, later = make_runtime(), Stub("b")
    first = Stub("a", ToolResult(False, "não existe"))
    outcome = make(rt, first, later).run(new_task(rt, "a", "b").id)
    assert not outcome.ok and outcome.message == "não existe"
    assert len(first.calls) == 1 and later.calls == []
    assert [s.status for s in outcome.task.steps] == ["failed", "pending"]


def test_tool_exceptions_become_failures_not_crashes(make_runtime):
    rt = make_runtime()
    outcome = make(rt, Stub("a", RuntimeError("boom"))).run(new_task(rt, "a").id)
    assert not outcome.ok and "Erro interno em a: RuntimeError" in outcome.message


def test_unknown_tool_and_bad_arguments_fail_cleanly(make_runtime):
    rt = make_runtime()
    assert "Não conheço" in make(rt).run(new_task(rt, "fantasma").id).message

    class Picky(Stub):
        def action(self, args):
            raise ValueError("falta algo")

    outcome = make(rt, Picky("p")).run(new_task(rt, "p").id)
    assert not outcome.ok and "Pedido inválido: falta algo" in outcome.message


def test_denied_actions_never_reach_the_tool(make_runtime):
    rt = make_runtime("strict", DenyAll())
    risky = Stub("a", risk=Risk.DESTRUCTIVE)
    outcome = make(rt, risky).run(new_task(rt, "a").id)
    assert not outcome.ok and outcome.message.startswith("Ação negada")
    assert risky.calls == [] and outcome.task.steps[0].result["denied"] is True


def test_approval_is_asked_once_even_when_the_step_is_retried(make_runtime):
    approver = Approver(True)
    rt = make_runtime("strict", approver)
    tool = Stub("a", ToolResult(False, "de novo", retryable=True), ToolResult(True, "ok"), risk=Risk.WRITE)
    assert make(rt, tool).run(new_task(rt, "a").id).ok
    assert len(approver.asked) == 1 and len(tool.calls) == 2


def test_crash_mid_task_then_resume_does_not_repeat_finished_steps(make_runtime):
    first_rt = make_runtime()
    a, b, c = Stub("a"), Stub("b", Crash()), Stub("c")
    task = new_task(first_rt, "a", "b", "c")
    with pytest.raises(Crash):
        make(first_rt, a, b, c).run(task.id)
    assert first_rt.tasks.require(task.id).status == "running"

    second_rt = make_runtime()
    outcomes = make(second_rt, a, b, c).resume()
    assert [o.ok for o in outcomes] == [True]
    assert len(a.calls) == 1 and len(b.calls) == 2 and len(c.calls) == 1
    assert second_rt.tasks.require(task.id).status == "done"


def test_keyboard_interrupt_pauses_and_resume_continues(make_runtime):
    rt = make_runtime()
    a, b = Stub("a"), Stub("b", KeyboardInterrupt())
    executor = make(rt, a, b)
    task = new_task(rt, "a", "b")
    with pytest.raises(KeyboardInterrupt):
        executor.run(task.id)
    paused = rt.tasks.require(task.id)
    assert paused.status == "paused" and [s.status for s in paused.steps] == ["done", "pending"]
    assert executor.resume()[0].ok and len(a.calls) == 1


def test_resume_ignores_finished_and_failed_tasks(make_runtime):
    rt = make_runtime()
    done = new_task(rt, "a")
    rt.tasks.set_status(done.id, "done")
    failed = new_task(rt, "a")
    rt.tasks.set_status(failed.id, "failed", error="x")
    assert make(rt, Stub("a")).resume() == []

import pytest

from openjarvis.jarvis_core.memory import Database, StepSpec, TaskStore


def steps():
    return [
        StepSpec("localizar arquivo", "find_file", {"name": "a.odp"}),
        StepSpec("converter para pdf", "convert", {"to": "pdf"}),
        StepSpec("abrir resultado", "open_file"),
    ]


def test_create_stores_ordered_pending_steps(tasks):
    task = tasks.create("converter slides", steps())
    assert task.status == "pending"
    assert [s.tool for s in task.steps] == ["find_file", "convert", "open_file"]
    assert all(s.status == "pending" for s in task.steps)
    assert task.steps[0].args == {"name": "a.odp"}


def test_steps_advance_in_order(tasks):
    task = tasks.create("meta", steps())
    assert tasks.next_step(task.id).idx == 0
    tasks.start_step(task.id, 0)
    assert tasks.next_step(task.id) is None
    tasks.finish_step(task.id, 0, ok=True, result={"path": "/tmp/a.odp"})
    assert tasks.next_step(task.id).idx == 1
    assert tasks.require(task.id).steps[0].result == {"path": "/tmp/a.odp"}


def test_failed_step_blocks_until_reset(tasks):
    task = tasks.create("meta", steps())
    tasks.start_step(task.id, 0)
    tasks.finish_step(task.id, 0, ok=False, result="erro")
    assert tasks.next_step(task.id) is None
    tasks.reset_step(task.id, 0)
    step = tasks.next_step(task.id)
    assert step.idx == 0 and step.attempts == 1


def test_task_survives_a_crash_and_resumes(tmp_path):
    path = tmp_path / "state.db"
    first = Database(path)
    store = TaskStore(first)
    task = store.create("meta", steps())
    store.set_status(task.id, "running")
    store.start_step(task.id, 0)
    store.finish_step(task.id, 0, ok=True, result="ok")
    store.start_step(task.id, 1)
    first.close()

    second = Database(path)
    revived = TaskStore(second)
    assert revived.recover() == [task.id]
    resumed = revived.require(task.id)
    assert resumed.status == "interrupted"
    assert [s.status for s in resumed.steps] == ["done", "pending", "pending"]
    assert revived.next_step(task.id).idx == 1
    assert [t.id for t in revived.resumable()] == [task.id]
    second.close()


def test_finished_tasks_are_not_resumable(tasks):
    task = tasks.create("meta", steps())
    tasks.set_status(task.id, "done")
    assert tasks.resumable() == []
    assert tasks.list("done")[0].id == task.id


def test_unknown_ids_raise(tasks):
    with pytest.raises(KeyError):
        tasks.require("nope")
    task = tasks.create("meta", steps())
    with pytest.raises(KeyError):
        tasks.start_step(task.id, 99)

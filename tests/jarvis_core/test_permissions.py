from pathlib import Path

import pytest

from openjarvis.jarvis_core.memory import Database
from openjarvis.jarvis_core.permissions import (
    Action,
    AuditLog,
    DenyAll,
    Gate,
    Policy,
    Risk,
    TerminalApprover,
    Verdict,
)
from openjarvis.jarvis_core.permissions.policy import default_protected


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    return root


def make_policy(workspace, autonomy="strict", protected=()):
    return Policy(allowed_dirs=(workspace,), autonomy=autonomy, protected=protected)


def verdict(policy, risk, *paths):
    return policy.evaluate(Action(risk, "teste", paths=tuple(paths))).verdict


def test_read_inside_workspace_is_allowed(workspace):
    assert verdict(make_policy(workspace), Risk.READ, workspace / "a.txt") is Verdict.ALLOW


def test_read_outside_workspace_asks(workspace, tmp_path):
    assert verdict(make_policy(workspace), Risk.READ, tmp_path / "outro.txt") is Verdict.ASK


@pytest.mark.parametrize("autonomy, expected", [("strict", Verdict.ASK), ("balanced", Verdict.ALLOW)])
def test_write_inside_depends_on_autonomy(workspace, autonomy, expected):
    policy = make_policy(workspace, autonomy)
    assert verdict(policy, Risk.WRITE, workspace / "novo.txt") is expected


def test_write_and_delete_outside_workspace_are_denied(workspace, tmp_path):
    policy = make_policy(workspace, "balanced")
    assert verdict(policy, Risk.WRITE, tmp_path / "x") is Verdict.DENY
    assert verdict(policy, Risk.DESTRUCTIVE, tmp_path / "x") is Verdict.DENY


@pytest.mark.parametrize("autonomy", ["strict", "balanced"])
@pytest.mark.parametrize("risk", [Risk.DESTRUCTIVE, Risk.EXTERNAL, Risk.SYSTEM])
def test_dangerous_risks_are_never_auto_allowed(workspace, autonomy, risk):
    policy = make_policy(workspace, autonomy)
    assert verdict(policy, risk) is Verdict.ASK
    assert verdict(policy, risk, workspace / "a") is not Verdict.ALLOW


def test_symlink_cannot_escape_the_workspace(workspace, tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    (workspace / "atalho").symlink_to(outside)
    policy = make_policy(workspace, "balanced")
    assert verdict(policy, Risk.WRITE, workspace / "atalho" / "x.txt") is Verdict.DENY


def test_dotdot_traversal_is_resolved(workspace):
    policy = make_policy(workspace, "balanced")
    assert verdict(policy, Risk.WRITE, workspace / ".." / "fuga.txt") is Verdict.DENY


def test_protected_locations_are_denied_even_inside_workspace(workspace):
    secret_dir = workspace / "chaves"
    policy = make_policy(workspace, "balanced", protected=(secret_dir,))
    assert verdict(policy, Risk.READ, secret_dir / "k") is Verdict.DENY
    assert verdict(policy, Risk.READ, workspace / ".env") is Verdict.DENY


def test_default_protected_covers_ssh_and_own_data(tmp_path):
    home, jarvis_home = tmp_path / "home", tmp_path / "home" / ".openjarvis" / "jarvis_core"
    policy = Policy(allowed_dirs=(home,), autonomy="balanced",
                    protected=default_protected(home, jarvis_home))
    assert verdict(policy, Risk.READ, home / ".ssh" / "id_rsa") is Verdict.DENY
    assert verdict(policy, Risk.READ, jarvis_home / "settings.toml") is Verdict.DENY
    assert verdict(policy, Risk.READ, Path("/etc/shadow")) is Verdict.DENY


def test_home_as_root_does_not_block_its_own_workspace():
    protected = default_protected(Path("/root"), Path("/root/.openjarvis/jarvis_core"))
    assert Path("/root").resolve() not in protected


def test_unknown_risk_and_bad_autonomy_are_rejected(workspace):
    policy = make_policy(workspace)
    assert policy.evaluate(Action("shell", "x")).verdict is Verdict.DENY
    with pytest.raises(ValueError):
        make_policy(workspace, "total")


class Scripted:
    def __init__(self, answer=True, boom=False):
        self.answer, self.boom, self.calls = answer, boom, 0

    def approve(self, action, reason):
        self.calls += 1
        if self.boom:
            raise RuntimeError("falha no prompt")
        return self.answer


def make_gate(workspace, approver, tmp_path):
    db = Database(tmp_path / "audit.db")
    return Gate(make_policy(workspace), approver, AuditLog(db)), AuditLog(db), db


def test_gate_allow_does_not_prompt(workspace, tmp_path):
    approver = Scripted()
    gate, audit, db = make_gate(workspace, approver, tmp_path)
    assert gate.check(Action(Risk.READ, "ler", paths=(workspace / "a",))).allowed
    assert approver.calls == 0
    assert audit.recent()[0].allowed is True
    db.close()


def test_gate_ask_follows_the_approver(workspace, tmp_path):
    for answer in (True, False):
        gate, audit, db = make_gate(workspace, Scripted(answer), tmp_path)
        result = gate.check(Action(Risk.DESTRUCTIVE, "apagar", paths=(workspace / "a",)))
        assert result.allowed is answer
        db.close()


def test_gate_deny_never_prompts(workspace, tmp_path):
    approver = Scripted(True)
    gate, _, db = make_gate(workspace, approver, tmp_path)
    assert not gate.check(Action(Risk.WRITE, "x", paths=(tmp_path / "fora",))).allowed
    assert approver.calls == 0
    db.close()


def test_gate_fails_closed_when_the_approver_breaks(workspace, tmp_path):
    gate, _, db = make_gate(workspace, Scripted(boom=True), tmp_path)
    assert not gate.check(Action(Risk.SYSTEM, "mudar sistema")).allowed
    db.close()


def test_default_approver_denies_everything(workspace, tmp_path):
    gate, _, db = make_gate(workspace, DenyAll(), tmp_path)
    assert not gate.check(Action(Risk.EXTERNAL, "enviar mensagem")).allowed
    db.close()


def test_confirm_callback_matches_executor_signature(workspace, tmp_path):
    gate, audit, db = make_gate(workspace, Scripted(True), tmp_path)
    assert gate.confirm_callback()("Allow execution of tool 'shell_exec'?") is True
    assert audit.recent()[0].risk == "system"
    db.close()


@pytest.mark.parametrize("typed, expected", [("s", True), ("SIM", True), ("n", False), ("", False)])
def test_terminal_approver_only_accepts_explicit_yes(typed, expected):
    approver = TerminalApprover(ask=lambda prompt: typed)
    assert approver.approve(Action(Risk.SYSTEM, "x"), "motivo") is expected


def test_terminal_approver_denies_on_eof():
    def closed(prompt):
        raise EOFError

    assert TerminalApprover(ask=closed).approve(Action(Risk.SYSTEM, "x"), "m") is False

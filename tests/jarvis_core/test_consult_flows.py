import httpx
import pytest

from openjarvis.jarvis_core.advisor import Advisor
from openjarvis.jarvis_core.core import Jarvis
from openjarvis.jarvis_core.permissions import Risk
from openjarvis.jarvis_core.providers import (
    Ledger,
    Limits,
    OpenAICompatible,
    ProviderUnavailable,
    RateLimited,
    Router,
)
from openjarvis.jarvis_core.tools import build_tools

from .helpers import Approver, Clock, FakeProvider, FakeRunner

QUESTION = "qual a capital da Austrália?"


def build(runtime, providers, enabled=True, cross_check=1, clock=None, limits=None):
    clock = clock or Clock()
    router = Router(providers, Ledger(runtime.db, clock), limits=limits, clock=clock)
    advisor = Advisor(runtime, router, enabled=enabled, cross_check=cross_check)
    return Jarvis(runtime, build_tools(runtime, FakeRunner()), advisor=advisor)


def calls(*providers):
    return sum(len(p.calls) for p in providers)


def test_known_requests_never_consult_anyone(make_runtime, no_network):
    provider = FakeProvider("a")
    j = build(make_runtime(approver=Approver(True)), [provider])
    for text in ("quanto é 2+2", "que horas são?", "lembre que o céu é azul",
                 "o que você sabe sobre céu?", "liste os arquivos"):
        assert j.handle(text).kind == "done"
    assert provider.calls == []


def test_approved_knowledge_answers_before_any_provider(make_runtime, no_network):
    provider = FakeProvider("a")
    rt = make_runtime(approver=Approver(True))
    rt.knowledge.teach("O professor de redes se chama Carlos")
    response = build(rt, [provider]).handle("quem é o professor de redes?")
    assert response.kind == "done" and "Carlos" in response.text
    assert provider.calls == []


def test_unapproved_or_unrelated_knowledge_does_not_count_as_an_answer(make_runtime):
    provider = FakeProvider("a")
    rt = make_runtime(approver=Approver(True))
    rt.knowledge.propose("A capital da Austrália é Camberra")
    rt.knowledge.teach("O professor de redes se chama Carlos")
    response = build(rt, [provider]).handle(QUESTION)
    assert response.kind == "consulted" and len(provider.calls) == 1


def test_unknown_question_consults_exactly_one_provider_and_stores_a_proposal(make_runtime):
    provider = FakeProvider("a", "Camberra.")
    rt = make_runtime(approver=Approver(True))
    response = build(rt, [provider, FakeProvider("b")]).handle(QUESTION)
    assert response.kind == "consulted"
    assert response.text == "Camberra."
    [fact] = rt.knowledge.list(status="proposed")
    assert fact.source == "ia:a" and "Camberra" in fact.text
    assert rt.knowledge.search("Camberra") == []


def test_consultations_are_disabled_by_default(make_runtime):
    provider, approver = FakeProvider("a"), Approver(True)
    response = build(make_runtime(approver=approver), [provider], enabled=False).handle(QUESTION)
    assert response.kind == "needs_assistance" and "desativadas" in response.text
    assert provider.calls == [] and approver.asked == []


def test_enabled_without_providers_says_so(make_runtime):
    response = build(make_runtime(approver=Approver(True)), []).handle(QUESTION)
    assert response.kind == "needs_assistance" and "nenhum provedor" in response.text.lower()


def test_user_must_approve_before_the_question_leaves_the_machine(make_runtime):
    provider, approver = FakeProvider("a"), Approver(False)
    j = build(make_runtime(approver=approver), [provider, FakeProvider("b")])
    response = j.handle(QUESTION)
    assert response.kind == "needs_assistance" and "não autorizou" in response.text
    assert provider.calls == []
    [asked] = approver.asked
    assert asked.risk is Risk.EXTERNAL and "a, b" in asked.description


def test_approval_lasts_for_the_session_but_a_refusal_is_asked_again(make_runtime):
    approver, provider = Approver(True), FakeProvider("a")
    j = build(make_runtime(approver=approver), [provider])
    j.handle(QUESTION)
    j.handle("qual a capital do Canadá?")
    assert len(approver.asked) == 1 and len(provider.calls) == 2

    refuser = Approver(False)
    again = build(make_runtime(approver=refuser), [FakeProvider("a")])
    again.handle(QUESTION)
    again.handle("qual a capital do Canadá?")
    assert len(refuser.asked) == 2


def test_only_the_question_is_sent_never_memory_or_history(make_runtime):
    provider = FakeProvider("a")
    rt = make_runtime(approver=Approver(True))
    rt.knowledge.teach("Minha senha do wifi é batata123")
    j = build(rt, [provider])
    j.handle("lembre que moro em Campos do Jordão")
    j.handle(QUESTION)
    assert len(provider.calls) == 1
    assert "Campos do Jordão" in provider.calls[0]
    assert QUESTION in provider.calls[0]
    assert "batata123" not in provider.calls[0]


def test_a_rate_limited_provider_is_replaced_and_then_left_alone(make_runtime):
    a = FakeProvider("a", RateLimited(retry_after=300))
    b = FakeProvider("b", "Camberra.", "Ottawa.")
    rt = make_runtime(approver=Approver(True))
    j = build(rt, [a, b])
    assert "Camberra." in j.handle(QUESTION).text
    assert "Ottawa." in j.handle("qual a capital do Canadá?").text
    assert len(a.calls) == 1
    log = Ledger(rt.db).consultations()
    assert {(r["provider"], bool(r["ok"])) for r in log} == {("a", False), ("b", True)}
    assert all(r["reason"] == "unknown_intent" for r in log)


def test_an_exhausted_quota_switches_provider(make_runtime):
    a, b = FakeProvider("a"), FakeProvider("b")
    j = build(make_runtime(approver=Approver(True)), [a, b], limits={"a": Limits(daily_requests=1)})
    j.handle(QUESTION)
    j.handle("qual a capital do Canadá?")
    assert (len(a.calls), len(b.calls)) == (1, 1)


def test_everything_local_keeps_working_when_all_providers_are_down(make_runtime, workspace, no_network):
    def down(request):
        raise httpx.ConnectError("sem rede")

    providers = [OpenAICompatible(n, "https://api.test/v1", "m", transport=httpx.MockTransport(down))
                 for n in ("a", "b")]
    (workspace / "nota.pdf").write_text("x")
    runner = FakeRunner()
    rt = make_runtime(approver=Approver(True))
    clock = Clock()
    advisor = Advisor(rt, Router(providers, Ledger(rt.db, clock), clock=clock), enabled=True)
    j = Jarvis(rt, build_tools(rt, runner), advisor=advisor)

    failed = j.handle(QUESTION)
    assert failed.kind == "needs_assistance" and "nenhum consultor" in failed.text
    assert "a:" in failed.text and "b:" in failed.text

    assert j.handle("quanto é 2+3*4").text == "2+3*4 = 14"
    assert j.handle("lembre que gosto de café").kind == "done"
    assert "café" in j.handle("o que você sabe sobre café?").text
    assert j.handle("abra nota.pdf").kind == "done" and len(runner.spawned) == 1


def test_cross_check_reports_agreement_and_stores_both(make_runtime):
    a = FakeProvider("a", "A capital da Austrália é Camberra")
    b = FakeProvider("b", "Camberra é a capital da Austrália")
    rt = make_runtime(approver=Approver(True))
    response = build(rt, [a, b], cross_check=2).handle(QUESTION)
    assert "concordam" in response.text and "a:" not in response.text and "b:" not in response.text
    assert {f.source for f in rt.knowledge.list(status="proposed")} == {"ia:a", "ia:b"}


def test_cross_check_warns_when_answers_diverge(make_runtime):
    a = FakeProvider("a", "Camberra")
    b = FakeProvider("b", "Sydney é a maior cidade, mas não a capital oficial")
    response = build(make_runtime(approver=Approver(True)), [a, b], cross_check=2).handle(QUESTION)
    assert "divergem" in response.text


def test_cross_check_with_one_survivor_falls_back_to_a_single_answer(make_runtime):
    a, b = FakeProvider("a", ProviderUnavailable("fora")), FakeProvider("b", "Camberra.")
    response = build(make_runtime(approver=Approver(True)), [a, b], cross_check=2).handle(QUESTION)
    assert response.kind == "consulted" and response.text == "Camberra."


def test_pauses_persist_across_a_restart_of_the_whole_runtime(make_runtime):
    clock = Clock()
    first = make_runtime(approver=Approver(True))
    build(first, [FakeProvider("a", RateLimited(retry_after=600)), FakeProvider("b")], clock=clock).handle(QUESTION)
    first.close()

    a = FakeProvider("a")
    second = make_runtime(approver=Approver(True))
    build(second, [a, FakeProvider("b")], clock=clock).handle(QUESTION)
    assert a.calls == []


def test_secrets_never_reach_responses_or_the_consultation_log(make_runtime):
    secret = "sk-SEGREDO-999"
    echo = lambda request: httpx.Response(400, text=f"chave inválida {secret}")
    provider = OpenAICompatible("a", "https://api.test/v1", "m", api_key_env="K",
                                transport=httpx.MockTransport(echo), environ={"K": secret})
    rt = make_runtime(approver=Approver(True))
    response = build(rt, [provider]).handle(QUESTION)
    assert secret not in response.text
    assert secret not in str(Ledger(rt.db).consultations())
    assert secret not in str(rt.history.recent("default"))


def test_the_consultation_log_keeps_a_short_preview_of_what_was_sent(make_runtime):
    rt = make_runtime(approver=Approver(True))
    build(rt, [FakeProvider("a")]).handle("explique " + "x" * 500)
    assert len(Ledger(rt.db).consultations()[0]["question"]) == 200

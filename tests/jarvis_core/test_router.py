import pytest

from openjarvis.jarvis_core.providers import (
    AuthError,
    Ledger,
    Limits,
    NoProviderAvailable,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
    Router,
)

from .helpers import Clock, FakeProvider


@pytest.fixture
def clock():
    return Clock()


def make_router(db, clock, *providers, limits=None):
    return Router(providers, Ledger(db, clock), limits=limits, clock=clock)


def test_first_available_provider_answers_in_order(db, clock):
    a, b = FakeProvider("a"), FakeProvider("b")
    answer = make_router(db, clock, a, b).ask("oi")
    assert (answer.provider, answer.text) == ("a", "resposta de a")
    assert b.calls == []


def test_rate_limit_switches_provider_and_pauses_the_first(db, clock):
    a = FakeProvider("a", RateLimited(retry_after=120))
    b = FakeProvider("b")
    router = make_router(db, clock, a, b)
    assert router.ask("1").provider == "b"
    assert router.ask("2").provider == "b"
    assert len(a.calls) == 1
    clock.advance(121)
    assert router.ask("3").provider == "a"


def test_rate_limit_without_retry_after_uses_a_default_pause(db, clock):
    a, b = FakeProvider("a", RateLimited()), FakeProvider("b")
    router = make_router(db, clock, a, b)
    router.ask("1")
    clock.advance(59)
    router.ask("2")
    assert len(a.calls) == 1
    clock.advance(2)
    router.ask("3")
    assert len(a.calls) == 2


def test_breaker_opens_after_three_consecutive_failures(db, clock):
    a = FakeProvider("a", *[ProviderUnavailable("fora")] * 3, "voltou")
    b = FakeProvider("b")
    router = make_router(db, clock, a, b)
    for _ in range(4):
        assert router.ask("x").provider == "b"
    assert len(a.calls) == 3
    clock.advance(301)
    assert router.ask("x").provider == "a"


def test_a_success_resets_the_failure_count(db, clock):
    a = FakeProvider("a", ProviderUnavailable("1"), ProviderUnavailable("2"), "ok",
                     ProviderUnavailable("3"), ProviderUnavailable("4"), "ok")
    b = FakeProvider("b")
    router = make_router(db, clock, a, b)
    providers = [router.ask("x").provider for _ in range(6)]
    assert providers == ["b", "b", "a", "b", "b", "a"]


def test_auth_failure_pauses_the_provider_for_a_long_time(db, clock):
    a, b = FakeProvider("a", AuthError("recusada")), FakeProvider("b")
    router = make_router(db, clock, a, b)
    router.ask("1")
    clock.advance(3600)
    router.ask("2")
    assert len(a.calls) == 1


def test_a_rejected_request_tries_the_next_provider_without_pausing(db, clock):
    a = FakeProvider("a", ProviderError("pedido recusado"), "agora sim")
    b = FakeProvider("b")
    router = make_router(db, clock, a, b)
    assert router.ask("1").provider == "b"
    assert router.ask("2").provider == "a"


def test_daily_quota_is_respected_and_resets_next_day(db, clock):
    a, b = FakeProvider("a"), FakeProvider("b")
    router = make_router(db, clock, a, b, limits={"a": Limits(daily_requests=2)})
    assert [router.ask("x").provider for _ in range(4)] == ["a", "a", "b", "b"]
    assert len(a.calls) == 2
    clock.advance(86400 + 1)
    assert router.ask("x").provider == "a"


def test_per_minute_limit_is_respected(db, clock):
    a, b = FakeProvider("a"), FakeProvider("b")
    router = make_router(db, clock, a, b, limits={"a": Limits(per_minute=2)})
    assert [router.ask("x").provider for _ in range(3)] == ["a", "a", "b"]
    clock.advance(61)
    assert router.ask("x").provider == "a"


def test_skipped_providers_do_not_consume_quota(db, clock):
    a = FakeProvider("a")
    ledger = Ledger(db, clock)
    router = Router([a], ledger, limits={"a": Limits(daily_requests=1)}, clock=clock)
    router.ask("x")
    for _ in range(3):
        with pytest.raises(NoProviderAvailable):
            router.ask("x")
    assert ledger.used_today("a") == 1


def test_all_providers_failing_reports_every_reason(db, clock):
    a = FakeProvider("a", ProviderUnavailable("sem rede"))
    b = FakeProvider("b", RateLimited())
    with pytest.raises(NoProviderAvailable) as caught:
        make_router(db, clock, a, b).ask("x")
    message = str(caught.value)
    assert "a: sem rede" in message and "b: limite de uso atingido" in message


def test_no_providers_configured(db, clock):
    with pytest.raises(NoProviderAvailable, match="nenhum provedor configurado"):
        make_router(db, clock).ask("x")


def test_ask_many_uses_distinct_providers_and_tolerates_partial_success(db, clock):
    a, b, c = FakeProvider("a"), FakeProvider("b"), FakeProvider("c")
    both = make_router(db, clock, a, b, c).ask_many("x", 2)
    assert [r.provider for r in both] == ["a", "b"] and c.calls == []
    partial = make_router(db, clock, FakeProvider("p", ProviderUnavailable("x")), FakeProvider("q"))
    assert [r.provider for r in partial.ask_many("x", 2)] == ["q"]


def test_pauses_survive_a_restart(tmp_path, clock):
    from openjarvis.jarvis_core.memory import Database

    path = tmp_path / "persist.db"
    first = Database(path)
    make_router(first, clock, FakeProvider("a", RateLimited(retry_after=600)), FakeProvider("b")).ask("x")
    first.close()

    second = Database(path)
    a = FakeProvider("a")
    assert make_router(second, clock, a, FakeProvider("b")).ask("x").provider == "b"
    assert a.calls == []
    second.close()


def test_status_reports_usage_and_pauses(db, clock):
    router = make_router(db, clock, FakeProvider("a", RateLimited(retry_after=90)), FakeProvider("b"),
                         limits={"b": Limits(daily_requests=10)})
    router.ask("x")
    a, b = router.status()
    assert (a.name, a.blocked_reason, round(a.blocked_for)) == ("a", "limite de uso", 90)
    assert (b.name, b.used_today, b.daily_limit, b.blocked_reason) == ("b", 1, 10, None)

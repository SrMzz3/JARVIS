import pytest

from openjarvis.jarvis_core.memory import Database, History, Knowledge


def test_taught_fact_is_approved_and_searchable(knowledge):
    fact = knowledge.teach("Meu professor de redes se chama Carlos", kind="taught")
    assert fact.status == "approved"
    assert [f.id for f in knowledge.search("professor redes")] == [fact.id]


def test_search_ignores_accents_and_case(knowledge):
    knowledge.teach("Prefiro respostas curtas e diretas", kind="preference")
    assert knowledge.search("RESPOSTAS curtás")


def test_proposed_fact_is_hidden_until_approved(knowledge):
    fact = knowledge.propose("A capital da Austrália é Camberra", source="https://x.test")
    assert knowledge.search("capital Austrália") == []
    assert knowledge.search("capital Austrália", include_unapproved=True)[0].id == fact.id
    knowledge.approve(fact.id)
    assert knowledge.search("capital Austrália")[0].status == "approved"


def test_rejected_fact_never_resurfaces_from_a_new_proposal(knowledge):
    fact = knowledge.propose("Informação duvidosa sobre algo", source="web")
    knowledge.reject(fact.id)
    again = knowledge.propose("informação  duvidosa sobre algo", source="web")
    assert again.id == fact.id and again.status == "rejected"
    assert knowledge.search("duvidosa", include_unapproved=True) == []


def test_user_teaching_promotes_an_existing_proposal(knowledge):
    proposed = knowledge.propose("Python foi criado por Guido", kind="research")
    taught = knowledge.teach("Python foi criado por Guido", kind="research")
    assert taught.id == proposed.id and taught.status == "approved"


def test_correct_replaces_text_and_approves(knowledge):
    fact = knowledge.propose("O evento é na sexta", kind="research")
    fixed = knowledge.correct(fact.id, "O evento é no sábado")
    assert fixed.status == "approved"
    assert knowledge.search("sábado")[0].id == fact.id
    assert knowledge.search("sexta") == []


def test_correct_rejects_duplicate_text(knowledge):
    a = knowledge.teach("fato um", kind="taught")
    knowledge.teach("fato dois", kind="taught")
    with pytest.raises(ValueError):
        knowledge.correct(a.id, "Fato  Dois")


def test_forget_removes_fact_and_index(knowledge):
    fact = knowledge.teach("segredo temporário do usuário")
    assert knowledge.forget(fact.id) is True
    assert knowledge.get(fact.id) is None
    assert knowledge.search("segredo") == []
    assert knowledge.forget(fact.id) is False


def test_invalid_inputs(knowledge):
    with pytest.raises(ValueError):
        knowledge.teach("   ")
    with pytest.raises(ValueError):
        knowledge.teach("algo", kind="conversa")
    with pytest.raises(KeyError):
        knowledge.approve(999)


def test_search_survives_query_with_special_characters(knowledge):
    knowledge.teach("usuário gosta de café")
    assert knowledge.search('café" OR *') != []
    assert knowledge.search("!!! ???") == []


def test_like_fallback_when_fts_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(Database, "_init_fts", lambda self: False)
    db = Database(tmp_path / "nofts.db")
    store = Knowledge(db)
    fact = store.teach("Gosto de música clássica")
    assert [f.id for f in store.search("música")] == [fact.id]
    assert store.forget(fact.id)
    db.close()


def test_history_is_separate_from_knowledge(db, knowledge):
    history = History(db)
    history.append("s1", "user", "o céu é verde")
    assert knowledge.search("céu verde", include_unapproved=True) == []
    assert [e.text for e in history.recent("s1")] == ["o céu é verde"]
    history.clear("s1")
    assert history.recent("s1") == []


def test_persistence_across_connections(tmp_path):
    path = tmp_path / "persist.db"
    first = Database(path)
    Knowledge(first).teach("lembrar disto depois")
    first.close()
    second = Database(path)
    assert Knowledge(second).search("lembrar")
    second.close()

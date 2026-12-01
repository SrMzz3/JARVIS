import pytest

from openjarvis.jarvis_core.reasoning import parse


@pytest.mark.parametrize("phrase, name, slots", [
    ("quanto é 2+3*4?", "calculate", {"expression": "2+3*4"}),
    ("calcule 15% de 200", "calculate", {"expression": "(15/100*200)"}),
    ("quanto é 10 dividido por 4", "calculate", {"expression": "10 / 4"}),
    ("quanto é 2 elevado a 10", "calculate", {"expression": "2 ** 10"}),
    ("what is 12/4", "calculate", {"expression": "12/4"}),
    ("2 + 2", "calculate", {"expression": "2 + 2"}),
    ("que horas são?", "time_now", {}),
    ("what time is it", "time_now", {}),
    ("que dia é hoje", "time_now", {}),
    ("abra o relatório de redes", "open_file", {"name": "relatório de redes"}),
    ("abra as notas", "open_file", {"name": "notas"}),
    ("abra o arquivo relatório.odt", "open_file", {"name": "relatório.odt"}),
    ("open notas.pdf", "open_file", {"name": "notas.pdf"}),
    ('abra "Meu Trabalho Final.docx"', "open_file", {"name": "Meu Trabalho Final.docx"}),
    ("converta aula1.pptx para pdf", "convert", {"name": "aula1.pptx", "target": "pdf"}),
    ("converter minha apresentação em pdf", "convert", {"name": "apresentação", "target": "pdf"}),
    ("convert musica.wav to mp3", "convert", {"name": "musica.wav", "target": "mp3"}),
    ("converta o relatório de redes para pdf", "convert", {"name": "relatório de redes", "target": "pdf"}),
    ("apresente aula1.odp", "present", {"name": "aula1.odp"}),
    ("inicie os slides aula.pptx", "present", {"name": "aula.pptx"}),
    ("liste os arquivos", "list_files", {}),
    ("encontre o arquivo contrato", "find_file", {"name": "contrato"}),
    ("lembre que meu professor de redes é o Carlos", "remember", {"text": "meu professor de redes é o Carlos"}),
    ("remember that I like short answers", "remember", {"text": "I like short answers"}),
    ("o que você sabe sobre redes?", "recall", {"query": "redes"}),
    ("retome a tarefa", "resume", {}),
    ("procure no meu codigo por build_jarvis", "search_own_code", {"query": "build_jarvis"}),
    ("busque no projeto por function build_tools", "search_own_code", {"query": "function build_tools"}),
    ("leia o arquivo assemble.py do projeto", "read_own_code", {"name": "assemble.py"}),
    ("mostre o codigo de src/openjarvis/jarvis_core/core.py no projeto", "read_own_code", {"name": "src/openjarvis/jarvis_core/core.py"}),
])
def test_known_phrases(phrase, name, slots):
    intent = parse(phrase)
    assert intent.name == name
    assert {k: intent.slots.get(k) for k in slots} == slots
    assert intent.missing == ()


@pytest.mark.parametrize("phrase, name, missing", [
    ("abra", "open_file", ("name",)),
    ("converta", "convert", ("name", "target")),
    ("converta aula.odp", "convert", ("target",)),
])
def test_missing_slots_are_reported(phrase, name, missing):
    intent = parse(phrase)
    assert (intent.name, intent.missing) == (name, missing)


@pytest.mark.parametrize("phrase", [
    "qual o sentido da vida",
    "pesquise na internet sobre gatos",
    "oi tudo bem?",
    "escreva um poema sobre o mar",
    "apresentação de redes",
    "",
])
def test_open_ended_requests_stay_unknown(phrase):
    assert parse(phrase).known is False


def test_the_noun_apresentacao_is_not_the_verb_apresentar():
    assert parse("converter minha apresentação em pdf").name == "convert"


def test_accents_and_case_do_not_break_matching():
    assert parse("QUE HORAS SÃO").name == "time_now"
    assert parse("Abra o RELATÓRIO.PDF").slots["name"] == "RELATÓRIO.PDF"

import pytest

from openjarvis.jarvis_core.planner import Clarification, Plan, plan
from openjarvis.jarvis_core.reasoning import parse


def steps_of(phrase):
    outline = plan(parse(phrase))
    assert isinstance(outline, Plan)
    return [(s.tool, s.args) for s in outline.steps]


@pytest.mark.parametrize("phrase, tool", [
    ("quanto é 2+2", "calculate"), ("que horas são", "time_now"),
    ("liste os arquivos", "list_files"), ("encontre o arquivo contrato", "find_file"),
    ("lembre que gosto de café", "remember"), ("o que você sabe sobre café", "recall"),
    ("procure no meu codigo por build_jarvis", "search_own_code"),
    ("leia o arquivo assemble.py do projeto", "read_own_code"),
])
def test_single_step_plans(phrase, tool):
    assert [t for t, _ in steps_of(phrase)] == [tool]


def test_opening_by_name_locates_first_then_opens_the_result():
    assert steps_of("abra o relatório de redes") == [
        ("find_file", {"name": "relatório de redes"}),
        ("open_file", {"path": {"$step": 0, "key": "path"}}),
    ]


def test_convert_carries_the_target_format():
    assert steps_of("converta aula.pptx para pdf") == [
        ("find_file", {"name": "aula.pptx"}),
        ("convert", {"path": {"$step": 0, "key": "path"}, "target": "pdf"}),
    ]


def test_explicit_paths_skip_the_search():
    assert steps_of("apresente ~/Jarvis/aula.odp") == [("present", {"path": "~/Jarvis/aula.odp"})]


@pytest.mark.parametrize("phrase, question", [
    ("abra", "Qual arquivo?"),
    ("converta aula.odp", "Para qual formato devo converter?"),
])
def test_missing_information_becomes_a_question(phrase, question):
    outline = plan(parse(phrase))
    assert outline == Clarification(question)


@pytest.mark.parametrize("phrase", ["qual o sentido da vida", "retome a tarefa"])
def test_unplannable_requests_return_none(phrase):
    assert plan(parse(phrase)) is None

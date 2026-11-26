from datetime import datetime

import pytest

from openjarvis.jarvis_core.tools.calc import Calculate, TimeNow, evaluate, format_number


def test_arithmetic_precedence_and_parentheses():
    assert evaluate("2+3*4") == 14
    assert evaluate("(2+3)*4") == 20
    assert evaluate("-3 + 10 % 4") == -1
    assert evaluate("2 ** 10") == 1024


@pytest.mark.parametrize("hostile", [
    "__import__('os').system('echo x')",
    "open('/etc/passwd')",
    "2 ** 100000",
    "1 + a",
    "(lambda: 1)()",
    "1" + "+1" * 200,
])
def test_hostile_expressions_are_rejected(hostile):
    with pytest.raises(ValueError):
        evaluate(hostile)


def test_tool_reports_errors_without_raising():
    tool = Calculate()
    assert tool.run({"expression": "1/0"}).message == "Divisão por zero."
    assert not tool.run({"expression": "2 ** 100000"}).ok
    assert tool.run({"expression": "2+3*4"}).message == "2+3*4 = 14"
    assert tool.run({"expression": "15/100*200", "label": "15% de 200"}).message == "15% de 200 = 30"


@pytest.mark.parametrize("value, text", [(14, "14"), (30.0, "30"), (2.5, "2,5"), (0.1 + 0.2, "0,3")])
def test_numbers_use_the_brazilian_decimal_comma(value, text):
    assert format_number(value) == text


def test_time_now_uses_the_injected_clock():
    tool = TimeNow(lambda: datetime(2026, 11, 19, 14, 5))
    assert tool.run({}).message == "Agora são 14:05 de 19/11/2026, quinta-feira."

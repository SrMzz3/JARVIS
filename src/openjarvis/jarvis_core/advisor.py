from __future__ import annotations

import re

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.providers import NoProviderAvailable, Router
from openjarvis.jarvis_core.providers.router import Answer, summarize
from openjarvis.jarvis_core.reasoning.intent import fold
from openjarvis.jarvis_core.response import Response
from openjarvis.jarvis_core.runtime import Runtime

NEEDS_HELP = "Isso foge do que sei fazer sozinho por enquanto."
STOPWORDS = {
    "sobre", "qual", "quais", "quem", "como", "onde", "quando", "porque", "isso", "essa",
    "esse", "para", "voce", "algo", "what", "about", "that", "this", "have", "your",
    "with", "which", "where", "when", "does", "meu", "minha", "tenho", "fale", "diga",
}
MIN_OVERLAP = 0.6
MAX_STORED = 600
AGREEMENT = 0.5


class Advisor:
    def __init__(self, runtime: Runtime, router: Router | None = None,
                 enabled: bool = False, cross_check: int = 1):
        self._rt = runtime
        self._router = router
        self._enabled = enabled
        self._cross_check = cross_check
        self._consented = False

    def help(self, question: str, reason: str = "unknown_intent", context=()) -> Response:
        known = self._from_knowledge(question)
        if known:
            return Response("done", known)
        unavailable = self._why_unavailable()
        if unavailable:
            return Response("needs_assistance", f"{NEEDS_HELP} {unavailable}")
        if not self._permitted():
            return Response("needs_assistance", f"{NEEDS_HELP} Você não autorizou consultar uma IA externa.")
        transcript = [f"{item.role}: {item.text}" for item in context[-10:]]
        prompt = question
        if transcript:
            prompt = (
                "Você é o JARVIS, assistente pessoal. Responda em português natural. "
                "Use o histórico abaixo para entender referências e perguntas de continuação. "
                "Não invente fatos que não estejam no histórico; se faltar contexto, pergunte. "
                "Não mencione nomes de provedores, APIs ou detalhes internos.\n\n"
                "HISTÓRICO RECENTE:\n" + "\n".join(transcript) +
                "\n\nMENSAGEM ATUAL:\n" + question
            )
        return self._consult(question, reason, prompt=prompt)

    def _why_unavailable(self) -> str | None:
        if not self._enabled:
            return "As consultas externas estão desativadas."
        if self._router is None or not self._router.names:
            return "Não há nenhum provedor de IA configurado."
        return None

    def _permitted(self) -> bool:
        if self._consented:
            return True
        names = ", ".join(self._router.names)
        action = Action(Risk.EXTERNAL, f"enviar sua pergunta a uma IA externa ({names})", tool="advisor")
        self._consented = self._rt.gate.check(action).allowed
        return self._consented

    def _consult(self, question: str, reason: str, prompt: str | None = None) -> Response:
        ledger = self._router.ledger
        try:
            answers = self._router.ask_many(prompt or question, self._cross_check)
        except NoProviderAvailable as err:
            for attempt in err.attempts:
                ledger.log_consultation(reason, attempt.provider, False, attempt.detail, question)
            return Response("needs_assistance",
                            f"Não consegui falar com nenhum consultor agora ({summarize(err.attempts)}). "
                            "O restante continua funcionando sem eles.")
        for attempt in self._router.last_attempts:
            ledger.log_consultation(reason, attempt.provider, attempt.ok, attempt.detail, question)
        ids = [self._store(question, a) for a in answers]
        return Response("consulted", _compose(answers, ids))

    def _store(self, question: str, answer: Answer) -> int:
        text = f"{question} — {answer.text}"[:MAX_STORED]
        return self._rt.knowledge.propose(text, kind="research", source=f"ia:{answer.provider}").id

    def _from_knowledge(self, question: str) -> str | None:
        tokens = _content_tokens(question)
        if not tokens:
            return None
        scored = []
        for fact in self._rt.knowledge.search(question, limit=10):
            words = set(re.findall(r"\w+", fold(fact.text)))
            ratio = sum(t in words for t in tokens) / len(tokens)
            if ratio >= MIN_OVERLAP:
                scored.append((ratio, fact))
        if not scored:
            return None
        best = [f.text for _, f in sorted(scored, key=lambda x: -x[0])[:3]]
        return "Pelo que você me ensinou:\n" + "\n".join(best)


def _content_tokens(text: str) -> list[str]:
    words = re.findall(r"\w+", fold(text))
    return [w for w in dict.fromkeys(words) if len(w) >= 4 and w not in STOPWORDS]


def _agree(first: str, second: str) -> bool:
    a, b = set(_content_tokens(first)), set(_content_tokens(second))
    return bool(a and b) and len(a & b) / len(a | b) >= AGREEMENT


def _compose(answers: list[Answer], ids: list[int]) -> str:
    if len(answers) == 1:
        return answers[0].text
    if _agree(answers[0].text, answers[1].text):
        return answers[0].text + "\n\nAs informações consultadas concordam no essencial."
    return (answers[0].text + "\n\nAs informações consultadas divergem. "
            "Vale conferir os detalhes antes de tomar uma decisão.")

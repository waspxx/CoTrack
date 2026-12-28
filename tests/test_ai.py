import pytest
import requests

import app as cotrack
from helpers import Reply


@pytest.fixture
def config(monkeypatch):
    """Imposta le chiavi AI per la durata del test."""
    def set_config(**values):
        for key, value in values.items():
            monkeypatch.setitem(cotrack.app.config, key, value)
    set_config(GEMINI_API_KEY="", OPENROUTER_API_KEY="", GEMINI_MODEL_PRIMARY="primario", GEMINI_MODEL_FALLBACK="riserva")
    return set_config


@pytest.fixture
def gemini(config, monkeypatch):
    """Gemini simulato: i modelli in .broken sollevano un errore, .calls registra le richieste."""
    config(GEMINI_API_KEY="k", AI_PROVIDER="gemini")

    class Fake:
        broken, calls, text = set(), [], "risposta"

        def __init__(self, **kwargs):
            self.models = self

        def generate_content(self, model, contents):
            Fake.calls.append((model, contents))
            if model in Fake.broken:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return type("Response", (), {"text": Fake.text})

    monkeypatch.setattr(cotrack.genai, "Client", Fake)
    return Fake


def test_gemini_uses_primary_model_with_full_prompt(gemini):
    result = cotrack.execute_ai_completion("domanda", system_instruction="istruzioni",
                                           history=[{"role": "user", "content": "prima"}])
    assert (result["success"], result["text"], result["model"]) == (True, "risposta", "primario")
    [(_, prompt)] = gemini.calls
    assert prompt.index("istruzioni") < prompt.index("prima") < prompt.index("domanda")


def test_gemini_falls_back_on_error(gemini):
    gemini.broken = {"primario"}
    result = cotrack.execute_ai_completion("domanda")
    assert (result["success"], result["model"]) == (True, "riserva")
    assert [model for model, _ in gemini.calls] == ["primario", "riserva"]


def test_gemini_reports_error_when_both_models_fail(gemini):
    gemini.broken = {"primario", "riserva"}
    result = cotrack.execute_ai_completion("domanda")
    assert result["success"] is False and "429" in result["error"]


def test_no_provider(config):
    assert cotrack.execute_ai_completion("domanda")["success"] is False


def test_openrouter_request(config, monkeypatch):
    config(OPENROUTER_API_KEY="k", AI_PROVIDER="openrouter", OPENROUTER_MODEL="modello")
    sent = []
    monkeypatch.setattr(requests, "post", lambda url, headers, json, timeout: sent.append((headers, json)) or
                        Reply({"choices": [{"message": {"content": "ok"}}]}))
    result = cotrack.execute_ai_completion("domanda", system_instruction="istruzioni", json_mode=True, max_tokens=9)
    assert (result["success"], result["text"], result["model"]) == (True, "ok", "modello")
    [(headers, body)] = sent
    assert headers["Authorization"] == "Bearer k"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["response_format"] == {"type": "json_object"} and body["max_tokens"] == 9


@pytest.mark.parametrize("reply", [Reply("limite", 429), Reply("<html>")])
def test_openrouter_errors(config, monkeypatch, reply):
    config(OPENROUTER_API_KEY="k", AI_PROVIDER="openrouter")
    monkeypatch.setattr(requests, "post", lambda *a, **k: reply)
    result = cotrack.execute_ai_completion("domanda")
    assert result["success"] is False and result["error"]


@pytest.mark.parametrize("text", ['[1]', '```json\n[1]\n```', '```\n[1]\n```', '  [1]\n'])
def test_markdown_fences(text):
    assert cotrack.strip_markdown_fences(text) == "[1]"

"""Tests de la configuration et de la communication Gemini."""

import os
from types import SimpleNamespace

import pytest

import ai_agent.llm as llm_module
from backend.core.config import Settings


def test_get_llm_raises_without_api_key(monkeypatch):
    settings = Settings(gemini_api_key="")
    monkeypatch.setattr(llm_module, "get_settings", lambda: settings)

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        llm_module.get_llm()


def test_get_llm_builds_model_with_settings(monkeypatch):
    settings = Settings(
        gemini_api_key="test-key",
        gemini_model="gemini-test",
        gemini_temperature=0.1,
    )
    captured = {}

    class FakeChat:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(llm_module, "get_settings", lambda: settings)
    monkeypatch.setattr(llm_module, "ChatGoogleGenerativeAI", FakeChat)

    llm_module.get_llm()

    assert captured["model"] == "gemini-test"
    assert captured["google_api_key"] == "test-key"
    assert captured["temperature"] == 0.1


def test_test_llm_connection_without_key(monkeypatch):
    settings = Settings(gemini_api_key="")
    monkeypatch.setattr(llm_module, "get_settings", lambda: settings)

    result = llm_module.test_llm_connection()

    assert result["ok"] is False
    assert "GEMINI_API_KEY" in result["error"]


def test_test_llm_connection_success(monkeypatch):
    settings = Settings(gemini_api_key="test-key", gemini_model="gemini-test")

    class FakeLLM:
        def invoke(self, prompt):
            return SimpleNamespace(content="OK")

    monkeypatch.setattr(llm_module, "get_settings", lambda: settings)
    monkeypatch.setattr(llm_module, "get_llm", lambda: FakeLLM())

    result = llm_module.test_llm_connection()

    assert result == {"ok": True, "model": "gemini-test", "response": "OK"}


def test_test_llm_connection_handles_errors(monkeypatch):
    settings = Settings(gemini_api_key="test-key", gemini_model="gemini-test")

    def broken_get_llm():
        raise RuntimeError("boom")

    monkeypatch.setattr(llm_module, "get_settings", lambda: settings)
    monkeypatch.setattr(llm_module, "get_llm", broken_get_llm)

    result = llm_module.test_llm_connection()

    assert result["ok"] is False
    assert "boom" in result["error"]


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_TESTS") != "1",
    reason="Test réel Gemini désactivé (RUN_LIVE_TESTS=1 pour l'activer)",
)
def test_live_gemini_connection():
    result = llm_module.test_llm_connection()
    assert result["ok"] is True

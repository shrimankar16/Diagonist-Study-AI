"""
Exercises the LLM (non-offline) code path with a fake provider, so prompt
building, JSON parsing/validation and index handling are tested without
an API key or network.
"""
import json

import pytest

from backend import rag_engine
from backend.providers import AIProvider, AIProviderError, OfflineProvider, _parse_json


class FakeLLM(AIProvider):
    name = "fake"
    is_offline = False
    replies: list = []

    def embed(self, texts, is_query=False):
        return OfflineProvider().embed(texts, is_query)

    def generate_text(self, prompt):
        return self.replies.pop(0)


def blocks():
    return [rag_engine.Block("Entropy is disorder.", "n.pdf", 3, "Entropy", "study_material", 0.9),
            rag_engine.Block("Carnot engines are ideal.", "n.pdf", 7, "Engines", "study_material", 0.8)]


def test_parse_json_handles_fences_and_chatter():
    assert _parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _parse_json('Sure! Here you go: {"a": 2} hope it helps') == {"a": 2}


def test_quiz_uses_metadata_citation_and_letter_answers(monkeypatch):
    fake = FakeLLM()
    fake.replies = [json.dumps({"questions": [
        {"type": "mcq", "question": "Q1?", "options": ["a", "b", "c", "d"], "correct_answer": "B",
         "explanation": "because", "source_index": 2},                      # letter answer, 1-based index
        {"type": "short", "question": "Q2?", "correct_answer": "x", "explanation": "y", "source_index": 99},  # bad index
    ]})]
    monkeypatch.setattr(rag_engine, "get_provider", lambda: fake)
    out = rag_engine.generate_quiz_questions("Entropy", blocks(), 2, [], 0)
    assert out[0]["correct_answer"] == "b"
    assert out[0]["citation"] == "n.pdf, Page 7"        # built from metadata of source #2
    assert out[1]["citation"] == "n.pdf, Page 7"        # out-of-range index is clamped, never crashes


def test_invalid_json_is_retried_once_then_fails(monkeypatch):
    fake = FakeLLM()
    fake.replies = ["not json", json.dumps({"questions": [
        {"type": "mcq", "question": "Q?", "options": ["a", "b"], "correct_answer": "a", "source_index": 1}]})]
    monkeypatch.setattr(rag_engine, "get_provider", lambda: fake)
    assert len(rag_engine.generate_quiz_questions("T", blocks(), 1, [], 0)) == 1

    fake.replies = ["nope", "still nope"]
    with pytest.raises(AIProviderError):
        rag_engine.generate_quiz_questions("T", blocks(), 1, [], 0)


def test_mcq_with_answer_outside_options_is_rejected(monkeypatch):
    fake = FakeLLM()
    bad = {"questions": [{"type": "mcq", "question": "Q?", "options": ["a", "b"], "correct_answer": "zzz", "source_index": 1}]}
    fake.replies = [json.dumps(bad), json.dumps(bad)]
    monkeypatch.setattr(rag_engine, "get_provider", lambda: fake)
    with pytest.raises(AIProviderError):
        rag_engine.generate_quiz_questions("T", blocks(), 1, [], 0)


def test_chat_never_calls_llm_without_context(monkeypatch):
    class Boom(FakeLLM):
        def generate_text(self, prompt):
            raise AssertionError("LLM must not be called with empty context")
    monkeypatch.setattr(rag_engine, "get_provider", lambda: Boom())
    assert rag_engine.answer_topic_question("T", "what?", [], []) == rag_engine.NOT_COVERED


def test_prompt_contains_grounding_rules_and_sources():
    prompt = rag_engine.build_grounded_quiz_prompt("Entropy", blocks(), 2, [])
    assert "Use ONLY the text" in prompt and "[Source 1: n.pdf, Page 3]" in prompt

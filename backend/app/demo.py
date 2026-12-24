"""Explicit demo mode: real retrieval and citation checks with a MockLLMProvider.

  uvicorn app.demo:create_demo_app --factory

Production (app.main:app) is unaffected. By default the persistent FAISS index and
Gemini query embeddings are used. PAYFLOW_DEMO_EMBEDDINGS=mock builds a throwaway
index in a temp directory instead, for running without network access.
"""
from __future__ import annotations

import os
import re
import tempfile
from typing import Sequence

from fastapi import FastAPI

from app.config import RagSettings, get_rag_settings
from app.main import create_app
from app.rag import (
    ABSTENTION_TOKEN,
    ChatMessage,
    FaissVectorStore,
    MockEmbeddingProvider,
    MockLLMProvider,
    PayFlowRagPipeline,
    build_default_rag_pipeline,
    load_payflow_kb_chunks,
)

DEMO_MODEL_ID = "mock-extractive-demo"

_EVIDENCE_RE = re.compile(
    r'<evidence id="(E\d+)"[^>]*language="(\w+)">\n(.*?)\n</evidence>', re.DOTALL
)
_WORD_RE = re.compile(r"[a-z]+|[\u0621-\u064A]+")
_DIACRITICS_RE = re.compile(r"[\u064B-\u0652\u0670]")
_STOPWORDS = frozenset(
    "a an the is are do does did what how much many for of to on in my i it can payflow "
    "wallet-app support offer please me we you "
    "ما هو هي هل كم في من على الى عن قديش شو اذا تبلغ تدعم يدعم".split()
)


def _terms(text: str) -> set[str]:
    """Lowercase content words with light English/Arabic normalization."""
    cleaned = _DIACRITICS_RE.sub("", text.lower())
    cleaned = re.sub("[أإآ]", "ا", cleaned).replace("ى", "ي")
    terms: set[str] = set()
    for word in _WORD_RE.findall(cleaned):
        if word in _STOPWORDS:
            continue
        if word[0] > "z":
            word = re.sub("^(وال|بال|ال)", "", word)
        elif len(word) > 3 and word.endswith("s"):
            word = word[:-1]
        terms.add(word)
    return terms


def extractive_demo_answer(
    messages: Sequence[ChatMessage],
    _max_tokens: int | None = None,
    _temperature: float | None = None,
) -> str:
    """Quote the best matching retrieved block, or abstain. A keyword heuristic, not an LLM."""
    system, user = messages[0].content, messages[-1].content
    language = "en" if system.startswith("You are") else "ar"
    # The user message is: label line, question, blank line, evidence
    question = user.split("\n\n", 1)[0].split("\n", 1)[-1]
    wanted = _terms(question)
    best: tuple[float, str, str] | None = None
    for ref, block_language, block in _EVIDENCE_RE.findall(user):
        if block_language != language or not wanted:
            continue
        coverage = len(wanted & _terms(block)) / len(wanted)
        if coverage >= 0.6 and (best is None or coverage > best[0]):
            best = (coverage, ref, block)
    if best is None:
        return ABSTENTION_TOKEN
    body = best[2].split("\n\n", 1)[-1].strip()
    return f"{body} [{best[1]}]"


def build_demo_pipeline(settings: RagSettings | None = None) -> PayFlowRagPipeline:
    cfg = settings or get_rag_settings()
    llm = MockLLMProvider(model_id=DEMO_MODEL_ID, handler=extractive_demo_answer)
    if os.getenv("PAYFLOW_DEMO_EMBEDDINGS", "").strip().lower() != "mock":
        return build_default_rag_pipeline(cfg, llm_provider=llm)

    embedder = MockEmbeddingProvider(dimension=256)
    store = FaissVectorStore(tempfile.mkdtemp(prefix="payflow-demo-index-"))
    store.sync_chunks(load_payflow_kb_chunks(settings=cfg), embedder)
    cfg = cfg.model_copy(update={"rag_min_similarity_score": 0.05})
    return build_default_rag_pipeline(
        cfg, embedding_provider=embedder, vector_store=store, llm_provider=llm
    )


def create_demo_app() -> FastAPI:
    return create_app(pipeline=build_demo_pipeline())

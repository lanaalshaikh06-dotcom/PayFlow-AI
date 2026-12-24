"""Synchronize the approved customer policy documents with the persistent FAISS index.

  python scripts/ingest_kb.py --check   # offline report, no API calls, no changes
  python scripts/ingest_kb.py           # initial or incremental sync (needs GEMINI_API_KEY)

Stop the API server before syncing and start it again afterwards.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import RagSettings, get_rag_settings  # noqa: E402
from app.rag import (  # noqa: E402
    APPROVED_CUSTOMER_POLICY_FILENAMES,
    BaseEmbeddingProvider,
    FaissVectorStore,
    GeminiEmbeddingProvider,
    load_payflow_kb_chunks,
)


def run(
    check: bool,
    settings: RagSettings | None = None,
    embedding_provider: BaseEmbeddingProvider | None = None,
) -> int:
    cfg = settings or get_rag_settings()
    # A missing file must never be treated as "delete all of its chunks"
    missing = [n for n in APPROVED_CUSTOMER_POLICY_FILENAMES if not (cfg.kb_dir / n).is_file()]
    if missing:
        print(f"ERROR: approved policy file(s) missing: {missing}. Index left unchanged.")
        return 1

    chunks = load_payflow_kb_chunks(settings=cfg)
    store = FaissVectorStore(cfg.indexes_dir)

    if check:
        if not store.exists():
            print(f"ERROR: no index at {cfg.indexes_dir}.")
            return 1
        store.load()
        report = store.detect_stale_chunks(chunks, prune_missing_sources=True)
        print(
            f"Index loaded: {len(store.chunks_by_id)} chunks, model {store.meta.get('model_id')}. "
            f"Pending: {len(report.new_chunk_ids)} new, {len(report.stale_chunk_ids)} stale."
        )
        return 2 if report.new_chunk_ids or report.stale_chunk_ids else 0

    provider = embedding_provider or GeminiEmbeddingProvider(settings=cfg)
    summary = store.sync_chunks(chunks, provider, prune_missing_sources=True)
    reloaded = FaissVectorStore(cfg.indexes_dir)
    reloaded.load()
    print(
        f"Sync complete: added={summary.added} removed={summary.removed} "
        f"reused={summary.reused_vectors} total={int(reloaded.index.ntotal)} (reload verified)."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report only; change nothing.")
    args = parser.parse_args()
    try:
        return run(check=args.check)
    except Exception as exc:  # report safely; the store keeps the previous index
        print(f"ERROR: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""RAG over the AI maturity framework.

Source: the Google Doc in FRAMEWORK_DOC_ID. If it isn't set, falls back to the local
framework/mock_ai_maturity_framework.md (handy for testing before the Doc exists).

Build the index:   uv run python -m readiness.framework_rag
The doc is split at each Heading 2, so every dimension's rubric is one chunk tagged with its section name.
"""

from __future__ import annotations

import threading
from functools import lru_cache

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.tools import tool
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter

from readiness import config


# Chroma's local database is not safe to use from several agents at the same moment on
# every machine (seen on Windows). One shared connection + one-at-a-time searches avoids that.
_CHROMA_LOCK = threading.Lock()


def get_embeddings() -> Embeddings:
    return OpenAIEmbeddings(model=config.EMBEDDING_MODEL)


def load_framework_markdown() -> tuple[str, str]:
    """Return (markdown, source_label)."""
    if config.FRAMEWORK_DOC_ID:
        from readiness.google_clients import fetch_doc_markdown

        return fetch_doc_markdown(config.FRAMEWORK_DOC_ID), f"Google Doc {config.FRAMEWORK_DOC_ID}"
    return config.LOCAL_FRAMEWORK_FILE.read_text(encoding="utf-8"), config.LOCAL_FRAMEWORK_FILE.name


def split_framework(markdown: str, source: str) -> list[Document]:
    splitter = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "title"), ("##", "section")])
    chunks = splitter.split_text(markdown)
    docs = []
    for c in chunks:
        section = c.metadata.get("section")
        if not section:
            continue  # skip the intro under the title
        docs.append(Document(page_content=f"## {section}\n\n{c.page_content}", metadata={"section": section, "source": source}))
    return docs


@lru_cache(maxsize=1)
def get_vectorstore() -> Chroma:
    """Open the index ONCE and reuse it. Opening a new Chroma connection on every search,
    from several agents at the same time, can trip up Chroma's internal bookkeeping."""
    return Chroma(
        collection_name=config.CHROMA_COLLECTION,
        embedding_function=get_embeddings(),
        persist_directory=str(config.CHROMA_DIR),
    )


def build_index() -> int:
    markdown, source = load_framework_markdown()
    docs = split_framework(markdown, source)
    if not docs:
        raise ValueError("No Heading 2 sections found in the framework. Use Google Docs heading styles.")
    with _CHROMA_LOCK:
        get_vectorstore.cache_clear()  # fresh connection for a rebuild
        store = get_vectorstore()
        store.reset_collection()
        store.add_documents(docs)
    return len(docs)


def search_framework_text(query: str, section: str = "", k: int = 3) -> list[dict]:
    where = {"section": section} if section else None
    with _CHROMA_LOCK:
        hits = get_vectorstore().similarity_search(query, k=k, filter=where)
    return [{"section": d.metadata["section"], "source": d.metadata["source"], "content": d.page_content} for d in hits]


@tool
def search_framework(query: str, section: str = "") -> list[dict]:
    """Search the internal AI maturity framework. Use section='<dimension name>' to get that dimension's
    level descriptors, and section='Scoring rules' for the scoring rules. Cite 'section' in your rationale."""
    results = search_framework_text(query, section=section)
    if not results and section:
        results = search_framework_text(f"{section} {query}")  # fall back to unfiltered search
    return results


if __name__ == "__main__":
    n = build_index()
    print(f"Indexed {n} framework sections into {config.CHROMA_DIR}")
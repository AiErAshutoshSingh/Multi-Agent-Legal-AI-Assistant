"""
LegalMind AI – RAG Retriever
Semantic retrieval from ChromaDB with query expansion and re-ranking.
"""

import asyncio
from typing import Optional

from llama_index.core import VectorStoreIndex
from llama_index.core.retrievers import VectorIndexRetriever

from app.core.config import settings
from app.core.logging import get_logger
from app.rag.indexer import configure_llama_index, get_index

logger = get_logger(__name__)


def _expand_query(query: str) -> list[str]:
    """
    Simple query expansion to improve retrieval.
    Generates legal synonym variations for better coverage.
    """
    legal_synonyms = {
        "arrested": ["detained", "custody", "arrest"],
        "bail": ["bail application", "bail bond", "anticipatory bail"],
        "contract": ["agreement", "deed", "covenant"],
        "property": ["immovable property", "real estate", "land"],
        "divorce": ["dissolution of marriage", "separation", "matrimonial"],
        "company": ["corporation", "firm", "enterprise", "business"],
        "cheque bounce": ["dishonour of cheque", "NI Act Section 138"],
        "notice": ["legal notice", "demand notice", "show cause"],
        "complaint": ["FIR", "police complaint", "grievance"],
        "tax": ["income tax", "GST", "taxation", "assessment"],
    }

    queries = [query]
    query_lower = query.lower()

    for key, synonyms in legal_synonyms.items():
        if key in query_lower:
            for synonym in synonyms[:2]:
                queries.append(query.replace(key, synonym))

    return list(set(queries[:3]))  # Return max 3 queries


async def retrieve_legal_documents(
    query: str,
    top_k: Optional[int] = None,
    collection_name: Optional[str] = None,
    use_query_expansion: bool = True,
) -> list[dict]:
    """
    Retrieve relevant legal documents from ChromaDB.

    Args:
        query: User's legal question
        top_k: Number of top results to return
        collection_name: Target ChromaDB collection
        use_query_expansion: Whether to expand the query for better recall

    Returns:
        List of document dicts with text, source, score, metadata
    """
    configure_llama_index()
    k = top_k or settings.llama_index_top_k

    try:
        index = await asyncio.to_thread(get_index, collection_name)
    except Exception as exc:
        logger.warning("Could not load vector index", error=str(exc))
        return []

    retriever = VectorIndexRetriever(index=index, similarity_top_k=k)

    queries = [query]
    if use_query_expansion:
        queries = _expand_query(query)

    # Retrieve for all queries and merge results
    all_nodes = []
    seen_texts = set()

    for q in queries:
        try:
            nodes = await asyncio.to_thread(retriever.retrieve, q)
            for node in nodes:
                text_hash = hash(node.text[:200])
                if text_hash not in seen_texts:
                    seen_texts.add(text_hash)
                    all_nodes.append(node)
        except Exception as exc:
            logger.warning("Retrieval failed for query", query=q, error=str(exc))

    # Sort by score and take top-k
    all_nodes.sort(key=lambda n: n.score or 0.0, reverse=True)
    top_nodes = all_nodes[:k]

    # Convert to standard dict format
    results = []
    for node in top_nodes:
        meta = node.metadata or {}
        results.append({
            "text": node.text,
            "source": meta.get("source", meta.get("file_name", "Legal Knowledge Base")),
            "section": meta.get("section"),
            "year": meta.get("year"),
            "url": meta.get("url"),
            "title": meta.get("title", meta.get("source", "")),
            "score": round(node.score or 0.0, 4),
            "metadata": meta,
        })

    logger.info(
        "Retrieved legal documents",
        query=query[:60],
        docs_found=len(results),
        top_score=results[0]["score"] if results else 0,
    )

    return results


async def retrieve_for_document_analysis(
    document_text: str,
    top_k: int = 3,
) -> list[dict]:
    """
    Retrieve relevant laws and cases for a given document's content.
    Used by the Document Analysis Agent.
    """
    # Use first 500 chars as query (most relevant context)
    query = document_text[:500]
    return await retrieve_legal_documents(query=query, top_k=top_k)

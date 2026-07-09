"""
LegalMind AI – Citation Agent
Generates structured legal citations referencing applicable laws,
landmark judgments, and authoritative sources.
"""

import json
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState, Citation
from app.core.logging import get_logger

logger = get_logger(__name__)

CITATION_SYSTEM_PROMPT = """You are a Legal Citation Agent specializing in Indian law.

Your task is to identify and generate structured citations for:
1. Constitutional provisions (Articles of the Constitution of India)
2. Statutory law (IPC, CrPC, CPC, BNS, BNSS, BSA, specific acts)
3. Supreme Court judgments (cite with AIR / SCC references)
4. High Court judgments
5. Government notifications and circulars

CITATION FORMAT:
Return a JSON array of citation objects. Each object must have:
{
  "title": "Full name of the law/case",
  "source": "Act name / Court name",
  "section": "Section/Article number if applicable",
  "year": "Year of enactment/judgment",
  "url": null,
  "relevance_score": 0.0-1.0
}

Return ONLY valid JSON array. No markdown, no explanation."""


@traceable(name="citation_agent")
async def citation_agent(state: AgentState) -> AgentState:
    """
    Citation Agent Node.

    Scans the generated legal analysis, research results, and
    retrieved documents to produce structured citations.
    """
    logger.info("Citation Agent invoked")

    # Gather all generated content for citation extraction
    all_content_parts = []

    if state.get("legal_analysis"):
        all_content_parts.extend(state["legal_analysis"])
    if state.get("research_results"):
        all_content_parts.extend(state["research_results"])
    if state.get("drafted_content"):
        all_content_parts.extend(state["drafted_content"])
    if state.get("relevant_laws"):
        all_content_parts.append("Laws mentioned: " + ", ".join(state["relevant_laws"]))
    if state.get("relevant_cases"):
        all_content_parts.append("Cases mentioned: " + ", ".join(state["relevant_cases"]))

    if not all_content_parts:
        return {**state, "citations": []}

    content_for_citation = "\n\n".join(all_content_parts)[:6000]

    llm = get_langchain_llm(streaming=False, temperature=0.0, max_tokens=2048)

    messages = [
        SystemMessage(content=CITATION_SYSTEM_PROMPT),
        HumanMessage(
            content=f"""
ORIGINAL QUERY: {state["user_query"]}

LEGAL CONTENT TO CITE:
{content_for_citation}

Extract and generate all legal citations referenced or applicable to this content.
Return a JSON array of citation objects.
"""
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        raw = response.content.strip()

        # Strip markdown fences
        if "```" in raw:
            parts = raw.split("```")
            raw = parts[1] if len(parts) > 1 else raw
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        citation_list = json.loads(raw)
        citations: list[Citation] = []

        for item in citation_list:
            try:
                citations.append(
                    Citation(
                        title=item.get("title", ""),
                        source=item.get("source", ""),
                        section=item.get("section"),
                        year=item.get("year"),
                        url=item.get("url"),
                        relevance_score=float(item.get("relevance_score", 0.8)),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue

        # Also add citations from retrieved docs
        for doc in state.get("retrieved_docs", [])[:3]:
            citations.append(
                Citation(
                    title=doc.get("title", doc.get("source", "Legal Document")),
                    source=doc.get("source", "Knowledge Base"),
                    section=doc.get("section"),
                    year=doc.get("year"),
                    url=doc.get("url"),
                    relevance_score=doc.get("score", 0.7),
                )
            )

        logger.info("Citation Agent completed", citations_count=len(citations))

        return {**state, "citations": citations}

    except (json.JSONDecodeError, Exception) as exc:
        logger.warning("Citation Agent parse error, returning empty", error=str(exc))
        return {**state, "citations": []}

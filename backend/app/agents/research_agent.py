"""
LegalMind AI – Research Agent
Searches indexed legal knowledge base, retrieves relevant case law,
statutes, and government documents using LlamaIndex RAG.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState
from app.core.logging import get_logger

logger = get_logger(__name__)

RESEARCH_SYSTEM_PROMPT = """You are a specialized Legal Research Agent for Indian law.

Your role is to:
1. Synthesize retrieved legal documents into coherent research findings
2. Identify relevant statutes, acts, and sections
3. Highlight key case law and precedents
4. Connect multiple legal sources into a coherent narrative
5. Flag any conflicts between sources or jurisdictional differences

Structure your research findings clearly with:
- Applicable Laws & Sections
- Relevant Case Law
- Key Precedents
- Research Summary

Always cite the source documents provided to you."""


@traceable(name="research_agent")
async def research_agent(state: AgentState) -> AgentState:
    """
    Research Agent Node.

    Responsibilities:
    - Use retrieved RAG documents to synthesize legal research
    - Identify applicable statutes from BNS, IPC, CrPC, BNSS, etc.
    - Extract relevant Supreme Court and High Court judgments
    - Build a comprehensive research foundation for other agents
    """
    logger.info("Research Agent invoked")

    retrieved_docs = state.get("retrieved_docs", [])

    if not retrieved_docs:
        logger.info("Research Agent: no documents retrieved, skipping synthesis")
        return {
            **state,
            "research_results": ["No relevant legal documents found in the knowledge base for this query."],
            "relevant_laws": [],
            "relevant_cases": [],
        }

    llm = get_langchain_llm(streaming=False)

    # Format retrieved documents for the LLM
    docs_text = "\n\n".join(
        f"[Document {i+1}] Source: {doc.get('source', 'Unknown')}\n"
        f"Section: {doc.get('section', 'N/A')}\n"
        f"Content: {doc.get('text', '')[:1000]}"
        for i, doc in enumerate(retrieved_docs[:6])
    )

    messages = [
        SystemMessage(content=RESEARCH_SYSTEM_PROMPT),
        HumanMessage(
            content=f"""
ORIGINAL QUERY: {state["user_query"]}

RETRIEVED LEGAL DOCUMENTS:
{docs_text}

Synthesize these documents into structured legal research findings relevant to the query.
"""
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        research = response.content

        # Extract mentioned laws and cases (simple heuristic extraction)
        relevant_laws = _extract_laws(research)
        relevant_cases = _extract_cases(research)

        logger.info(
            "Research Agent completed",
            laws_found=len(relevant_laws),
            cases_found=len(relevant_cases),
        )

        return {
            **state,
            "research_results": [research],
            "relevant_laws": relevant_laws,
            "relevant_cases": relevant_cases,
        }

    except Exception as exc:
        logger.error("Research Agent error", error=str(exc))
        return {
            **state,
            "research_results": [f"Research synthesis failed: {str(exc)}"],
        }


def _extract_laws(text: str) -> list[str]:
    """Heuristically extract mentioned legal acts from text."""
    import re

    acts = [
        "Indian Penal Code", "IPC", "Code of Criminal Procedure", "CrPC",
        "Bharatiya Nyaya Sanhita", "BNS", "Bharatiya Nagarik Suraksha Sanhita", "BNSS",
        "Bharatiya Sakshya Adhiniyam", "BSA", "Constitution of India",
        "Code of Civil Procedure", "CPC", "Consumer Protection Act",
        "Companies Act", "Income Tax Act", "Indian Evidence Act",
        "Hindu Marriage Act", "Transfer of Property Act",
        "Contract Act", "Negotiable Instruments Act",
    ]
    found = []
    for act in acts:
        if act.lower() in text.lower():
            found.append(act)
    return list(set(found))


def _extract_cases(text: str) -> list[str]:
    """Heuristically extract case citations from text."""
    import re
    # Match patterns like "AIR 2021 SC 123" or "2019 (3) SCC 45"
    patterns = [
        r"AIR\s+\d{4}\s+SC\s+\d+",
        r"\d{4}\s*\(\d+\)\s*SCC\s+\d+",
        r"\d{4}\s*\(\d+\)\s*SCR\s+\d+",
        r"Criminal Appeal No\. \d+",
        r"Writ Petition No\. \d+",
    ]
    found = []
    for pattern in patterns:
        matches = re.findall(pattern, text)
        found.extend(matches)
    return list(set(found))

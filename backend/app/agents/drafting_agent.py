"""
LegalMind AI – Drafting Agent
Drafts legal documents: notices, agreements, contracts, affidavits,
petitions, NDAs, complaints, and more.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState
from app.core.logging import get_logger

logger = get_logger(__name__)

DRAFTING_SYSTEM_PROMPT = """You are an expert Legal Drafting Agent specializing in Indian law.

You draft high-quality, legally sound documents including:
- Legal Notices (Section 80 CPC, Consumer Protection, etc.)
- Contracts & Agreements (Service, Employment, Lease, etc.)
- Non-Disclosure Agreements (NDAs)
- Affidavits (sworn statements)
- Court Petitions (Writ, PIL, Criminal, Civil)
- Complaints (Police, Consumer Forum, RERA, etc.)
- Partnership Deeds
- Power of Attorney

DRAFTING PRINCIPLES:
1. Use precise legal language and terminology
2. Include all essential clauses and recitals
3. Add proper jurisdiction and governing law clauses
4. Use Indian legal format and conventions
5. Include placeholder text in [BRACKETS] for user-specific details
6. Structure with proper headings, numbering, and sections
7. Add signature blocks and witness sections where appropriate
8. Include date, place, and party details

Always produce a complete, ready-to-use draft that a lawyer would be proud to submit."""

DOCUMENT_TEMPLATES = {
    "legal_notice": "Legal Notice under Section 80 CPC / Specific Act",
    "nda": "Non-Disclosure Agreement",
    "employment_contract": "Employment Contract",
    "lease_agreement": "Lease/Rental Agreement",
    "affidavit": "Affidavit",
    "power_of_attorney": "General/Special Power of Attorney",
    "complaint": "Complaint Letter/Petition",
    "partnership_deed": "Partnership Deed",
    "memorandum": "Memorandum of Understanding (MoU)",
    "service_agreement": "Service Agreement",
}


@traceable(name="drafting_agent")
async def drafting_agent(state: AgentState) -> AgentState:
    """
    Drafting Agent Node.

    Generates complete, legally formatted documents based on the user's
    request. Incorporates retrieved legal context for accuracy.
    """
    logger.info("Drafting Agent invoked")

    llm = get_langchain_llm(streaming=False, max_tokens=8192)

    # Build context from any retrieved legal docs
    context = ""
    if state.get("retrieved_docs"):
        relevant = [d for d in state["retrieved_docs"][:3]]
        context = "\n\n".join(
            f"Relevant Law - {d.get('source', '')}:\n{d.get('text', '')[:500]}"
            for d in relevant
        )

    messages = [
        SystemMessage(content=DRAFTING_SYSTEM_PROMPT),
        HumanMessage(
            content=f"""
USER REQUEST: {state["user_query"]}

RELEVANT LEGAL CONTEXT:
{context if context else "Draft based on standard Indian legal practice."}

Please draft the requested legal document. Use [PLACEHOLDER] for information
that the user needs to fill in. Make it complete and professionally formatted.
"""
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        draft = response.content

        logger.info("Drafting Agent completed", doc_length=len(draft))

        return {
            **state,
            "drafted_content": [draft],
        }

    except Exception as exc:
        logger.error("Drafting Agent error", error=str(exc))
        return {
            **state,
            "drafted_content": [f"Document drafting failed: {str(exc)}"],
            "error": str(exc),
        }

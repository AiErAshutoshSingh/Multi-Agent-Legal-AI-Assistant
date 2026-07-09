"""
LegalMind AI – Document Analysis Agent
Performs deep analysis on uploaded documents: clause extraction,
entity identification, risk detection, and legal recommendations.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState
from app.core.logging import get_logger

logger = get_logger(__name__)

DOCUMENT_ANALYSIS_SYSTEM_PROMPT = """You are a Legal Document Analysis Agent specializing in Indian law.

When analyzing a document, provide:

1. **Document Overview**
   - Document type (Contract, Notice, Agreement, Judgment, etc.)
   - Parties involved
   - Effective date and jurisdiction

2. **Key Clauses**
   - List important clauses with their implications
   - Flag unusual or one-sided clauses

3. **Entity Extraction**
   - Party names, dates, amounts, locations
   - Referenced laws and acts
   - Key obligations and rights

4. **Risk Assessment**
   - HIGH RISK: Clauses that could create significant liability
   - MEDIUM RISK: Ambiguous or potentially problematic clauses
   - LOW RISK: Minor concerns or omissions

5. **Legal Compliance Check**
   - Verify compliance with applicable Indian laws
   - Flag any illegal or unenforceable clauses

6. **Recommendations**
   - Specific clauses to add, modify, or remove
   - Negotiation points
   - Required legal disclosures

Be thorough, precise, and use proper legal terminology."""


@traceable(name="document_analysis_agent")
async def document_analysis_agent(state: AgentState) -> AgentState:
    """
    Document Analysis Agent Node.

    Analyzes legal documents using the OCR-extracted text from uploaded files.
    Provides comprehensive legal review with risk scoring.
    """
    logger.info("Document Analysis Agent invoked")

    # Check if there's document text to analyze
    doc_text = state.get("metadata", {}).get("document_text", "")
    retrieved_docs = state.get("retrieved_docs", [])

    if not doc_text and not retrieved_docs:
        return {
            **state,
            "document_analysis": [
                "No document text available for analysis. Please upload a document first."
            ],
        }

    # Use document text or retrieved content
    content_to_analyze = doc_text if doc_text else "\n\n".join(
        d.get("text", "") for d in retrieved_docs[:3]
    )

    llm = get_langchain_llm(streaming=False, max_tokens=6144)

    messages = [
        SystemMessage(content=DOCUMENT_ANALYSIS_SYSTEM_PROMPT),
        HumanMessage(
            content=f"""
USER QUERY: {state["user_query"]}

DOCUMENT CONTENT:
{content_to_analyze[:6000]}

Perform a comprehensive legal analysis of this document.
"""
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        analysis = response.content

        logger.info("Document Analysis Agent completed", chars=len(analysis))

        return {
            **state,
            "document_analysis": [analysis],
        }

    except Exception as exc:
        logger.error("Document Analysis Agent error", error=str(exc))
        return {
            **state,
            "document_analysis": [f"Document analysis failed: {str(exc)}"],
            "error": str(exc),
        }

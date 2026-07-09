"""
LegalMind AI – Legal Expert Agent
Answers legal questions, interprets laws, explains judgments,
and performs in-depth legal reasoning using Groq LLM.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState
from app.core.logging import get_logger
from app.prompts.legal_prompts import LEGAL_EXPERT_SYSTEM_PROMPT

logger = get_logger(__name__)


@traceable(name="legal_expert_agent")
async def legal_expert_agent(state: AgentState) -> AgentState:
    """
    Legal Expert Agent Node.

    Responsibilities:
    - Answer legal questions with statutory accuracy
    - Explain IPC, BNS, CrPC, BNSS, Constitution sections
    - Interpret court judgments
    - Perform structured legal reasoning (IRAC method)
    - Identify applicable laws and precedents

    Uses llama-3.3-70b-versatile for primary reasoning.
    Falls back to deepseek-r1 for complex multi-step analysis.
    """
    logger.info("Legal Expert Agent invoked", query=state["user_query"][:100])

    llm = get_langchain_llm(streaming=False)

    # Build context from retrieved docs
    context_parts = []
    if state.get("retrieved_docs"):
        for i, doc in enumerate(state["retrieved_docs"][:5], 1):
            context_parts.append(
                f"[Source {i}] {doc.get('source', 'Unknown')}:\n{doc.get('text', '')[:800]}"
            )

    context = "\n\n".join(context_parts) if context_parts else "No additional context retrieved."

    # Build conversation history
    history_text = ""
    if state.get("chat_history"):
        recent = state["chat_history"][-6:]  # Last 3 exchanges
        history_text = "\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in recent
        )

    # Format prompt
    user_prompt = f"""
CONVERSATION HISTORY:
{history_text if history_text else "This is the start of the conversation."}

RELEVANT LEGAL CONTEXT:
{context}

USER QUERY:
{state["user_query"]}

Please provide a thorough, accurate, and well-structured legal analysis.
"""

    messages = [
        SystemMessage(content=LEGAL_EXPERT_SYSTEM_PROMPT),
        HumanMessage(content=user_prompt),
    ]

    try:
        response = await llm.ainvoke(messages)
        analysis = response.content

        logger.info("Legal Expert Agent completed", chars=len(analysis))

        return {
            **state,
            "legal_analysis": [analysis],
            "model_used": "llama-3.3-70b-versatile",
        }
    except Exception as exc:
        logger.error("Legal Expert Agent error", error=str(exc))
        return {
            **state,
            "legal_analysis": [f"Legal analysis unavailable: {str(exc)}"],
            "error": str(exc),
        }

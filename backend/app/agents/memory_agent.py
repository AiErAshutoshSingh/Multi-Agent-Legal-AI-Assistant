"""
LegalMind AI – Memory Agent
Manages conversation context, user preferences, and session summaries.
Uses LangChain ConversationSummaryMemory for long-term context compression.
"""

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState
from app.core.logging import get_logger

logger = get_logger(__name__)

MEMORY_SYSTEM_PROMPT = """You are a Memory Consolidation Agent for LegalMind AI.

Your task is to:
1. Summarize the conversation history into a concise, information-dense summary
2. Preserve key legal facts, case details, and user-specific context
3. Highlight any ongoing legal matters the user has mentioned
4. Note user preferences (document type preferences, jurisdiction, etc.)

Create a summary that helps future agents understand the conversation context
without needing to read the full history. Be concise but thorough.
Keep it under 300 words."""


@traceable(name="memory_agent")
async def memory_agent(state: AgentState) -> AgentState:
    """
    Memory Agent Node.

    Responsibilities:
    - Summarize long conversation histories to prevent context overflow
    - Preserve important legal facts and user details
    - Extract user preferences for personalization
    """
    logger.info("Memory Agent invoked")

    chat_history = state.get("chat_history", [])

    # Only summarize if conversation is long enough (> 8 messages)
    if len(chat_history) < 8:
        return {
            **state,
            "conversation_summary": state.get("conversation_summary", ""),
        }

    llm = get_langchain_llm(streaming=False, temperature=0.0, max_tokens=512)

    history_text = "\n".join(
        f"{m['role'].upper()}: {m['content'][:500]}"
        for m in chat_history[-20:]  # Summarize last 20 messages
    )

    messages = [
        SystemMessage(content=MEMORY_SYSTEM_PROMPT),
        HumanMessage(
            content=f"""
EXISTING SUMMARY:
{state.get('conversation_summary', 'No previous summary.')}

RECENT CONVERSATION:
{history_text}

Please consolidate into an updated conversation summary.
"""
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        summary = response.content

        # Extract user preferences from the conversation
        preferences = _extract_preferences(chat_history)

        logger.info("Memory Agent: summary updated", length=len(summary))

        return {
            **state,
            "conversation_summary": summary,
            "user_preferences": {**state.get("user_preferences", {}), **preferences},
        }

    except Exception as exc:
        logger.warning("Memory Agent error (non-critical)", error=str(exc))
        return {**state}  # Memory failure is non-critical


def _extract_preferences(history: list[dict]) -> dict:
    """Extract simple user preferences from conversation history."""
    prefs = {}
    text = " ".join(m.get("content", "") for m in history).lower()

    # Jurisdiction preference
    if "delhi" in text:
        prefs["preferred_jurisdiction"] = "Delhi High Court"
    elif "bombay" in text or "mumbai" in text:
        prefs["preferred_jurisdiction"] = "Bombay High Court"
    elif "madras" in text or "chennai" in text:
        prefs["preferred_jurisdiction"] = "Madras High Court"

    # Document language preference
    if "hindi" in text:
        prefs["language"] = "hindi"

    return prefs

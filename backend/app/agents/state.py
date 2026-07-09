"""
LegalMind AI – LangGraph Agent State & Shared Types
Defines the shared state that flows through the entire agent graph.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional
from typing_extensions import TypedDict, Annotated
import operator


class AgentType(str, Enum):
    """Supported specialized agents."""
    ROUTER = "router"
    LEGAL_EXPERT = "legal_expert"
    RESEARCH = "research"
    DOCUMENT_ANALYSIS = "document_analysis"
    DRAFTING = "drafting"
    CITATION = "citation"
    MEMORY = "memory"


class TaskType(str, Enum):
    """Task categories for routing."""
    LEGAL_QUESTION = "legal_question"
    LEGAL_RESEARCH = "legal_research"
    DOCUMENT_ANALYSIS = "document_analysis"
    DOCUMENT_DRAFTING = "document_drafting"
    CITATION_GENERATION = "citation_generation"
    GENERAL = "general"


class Citation(TypedDict):
    """A single legal citation."""
    title: str
    source: str
    section: Optional[str]
    year: Optional[str]
    url: Optional[str]
    relevance_score: float


class AgentState(TypedDict):
    """
    Shared state object flowing through the LangGraph agent pipeline.
    Each agent reads from and writes to this state.
    """
    # Input
    user_id: str
    session_id: str
    user_query: str
    chat_history: list[dict[str, str]]

    # Routing
    task_type: Optional[TaskType]
    agents_to_invoke: list[AgentType]
    intent_confidence: float

    # Retrieved context
    retrieved_docs: list[dict[str, Any]]
    relevant_laws: list[str]
    relevant_cases: list[str]

    # Agent outputs (merged with operator.add for parallel execution)
    legal_analysis: Annotated[list[str], operator.add]
    research_results: Annotated[list[str], operator.add]
    document_analysis: Annotated[list[str], operator.add]
    drafted_content: Annotated[list[str], operator.add]
    citations: Annotated[list[Citation], operator.add]

    # Memory
    conversation_summary: Optional[str]
    user_preferences: dict[str, Any]

    # Final output
    final_response: Optional[str]
    sources: list[dict[str, Any]]
    metadata: dict[str, Any]

    # Control
    error: Optional[str]
    iterations: int
    model_used: str
    tokens_used: int
    latency_ms: int

"""
LegalMind AI – LangGraph Workflow Orchestrator
Builds and runs the multi-agent graph with parallel execution,
conditional routing, and streaming response synthesis.
"""

import asyncio
import time
from typing import AsyncGenerator, Optional

from langgraph.graph import END, StateGraph
from langgraph.graph.graph import CompiledGraph
from langsmith import traceable

from app.agents.citation_agent import citation_agent
from app.agents.document_agent import document_analysis_agent
from app.agents.drafting_agent import drafting_agent
from app.agents.groq_client import get_langchain_llm, groq_stream_completion
from app.agents.legal_expert import legal_expert_agent
from app.agents.memory_agent import memory_agent
from app.agents.research_agent import research_agent
from app.agents.router_agent import router_agent
from app.agents.state import AgentState, AgentType, TaskType
from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.legal_prompts import RESPONSE_SYNTHESIZER_PROMPT

logger = get_logger(__name__)


# ─── RAG Retriever Node ──────────────────────────────────────

async def rag_retriever_node(state: AgentState) -> AgentState:
    """
    RAG Retriever Node.
    Queries ChromaDB / LlamaIndex for relevant legal documents
    before routing to specialized agents.
    """
    try:
        from app.rag.retriever import retrieve_legal_documents

        docs = await retrieve_legal_documents(
            query=state["user_query"],
            top_k=settings.llama_index_top_k,
        )
        logger.info("RAG retrieved docs", count=len(docs))
        return {**state, "retrieved_docs": docs}
    except Exception as exc:
        logger.warning("RAG retrieval failed (non-critical)", error=str(exc))
        return {**state, "retrieved_docs": []}


# ─── Parallel Agent Executor ─────────────────────────────────

async def parallel_agent_executor(state: AgentState) -> AgentState:
    """
    Execute multiple agents in parallel based on the router's decision.
    Uses asyncio.gather for concurrent execution.
    """
    agents_to_invoke = state.get("agents_to_invoke", [AgentType.LEGAL_EXPERT])

    agent_map = {
        AgentType.LEGAL_EXPERT: legal_expert_agent,
        AgentType.RESEARCH: research_agent,
        AgentType.DOCUMENT_ANALYSIS: document_analysis_agent,
        AgentType.DRAFTING: drafting_agent,
    }

    # Select agents to run in parallel (exclude citation & memory — run sequentially after)
    parallel_agents = [
        agent_map[a] for a in agents_to_invoke
        if a in agent_map
    ]

    if not parallel_agents:
        parallel_agents = [legal_expert_agent]

    logger.info(
        "Running parallel agents",
        count=len(parallel_agents),
        agents=[a.__name__ for a in parallel_agents],
    )

    # Run all selected agents concurrently
    results = await asyncio.gather(
        *[agent_fn(state) for agent_fn in parallel_agents],
        return_exceptions=True,
    )

    # Merge all agent results into the state
    merged_state = dict(state)
    merged_state["legal_analysis"] = []
    merged_state["research_results"] = []
    merged_state["document_analysis"] = []
    merged_state["drafted_content"] = []

    for result in results:
        if isinstance(result, Exception):
            logger.error("Parallel agent error", error=str(result))
            continue
        if isinstance(result, dict):
            for key in ["legal_analysis", "research_results", "document_analysis", "drafted_content"]:
                if result.get(key):
                    merged_state[key] = merged_state.get(key, []) + result[key]
            # Carry over other fields
            for key in ["relevant_laws", "relevant_cases", "model_used"]:
                if result.get(key):
                    merged_state[key] = result[key]

    return merged_state


# ─── Response Synthesizer ────────────────────────────────────

async def response_synthesizer(state: AgentState) -> AgentState:
    """
    Synthesizes all agent outputs into a single coherent response.
    This is the final stage before streaming to the user.
    """
    logger.info("Synthesizing final response")

    # Gather all agent outputs
    content_parts = []

    if state.get("legal_analysis"):
        content_parts.extend(state["legal_analysis"])
    if state.get("research_results"):
        content_parts.extend(state["research_results"])
    if state.get("document_analysis"):
        content_parts.extend(state["document_analysis"])
    if state.get("drafted_content"):
        content_parts.extend(state["drafted_content"])

    if not content_parts:
        return {
            **state,
            "final_response": "I apologize, but I couldn't generate a response. Please try again.",
        }

    # If only one agent responded and content is clean, use it directly
    if len(content_parts) == 1:
        return {
            **state,
            "final_response": content_parts[0],
        }

    # Multiple agents: synthesize into coherent response
    llm = get_langchain_llm(streaming=False)
    from langchain_core.messages import HumanMessage, SystemMessage

    combined = "\n\n---\n\n".join(content_parts)[:8000]

    response = await llm.ainvoke([
        SystemMessage(content=RESPONSE_SYNTHESIZER_PROMPT),
        HumanMessage(content=f"""
ORIGINAL QUERY: {state["user_query"]}

AGENT OUTPUTS TO SYNTHESIZE:
{combined}

Create a single, coherent, well-structured response that integrates all the above insights.
"""),
    ])

    return {
        **state,
        "final_response": response.content,
    }


# ─── Conditional Edge Functions ──────────────────────────────

def should_use_research(state: AgentState) -> str:
    """Decide if we should invoke the research agent."""
    agents = state.get("agents_to_invoke", [])
    if AgentType.RESEARCH in agents:
        return "research"
    return "skip_research"


def route_after_router(state: AgentState) -> str:
    """After routing, always proceed to RAG retrieval."""
    return "rag_retrieve"


# ─── Build the LangGraph ─────────────────────────────────────

def build_legal_graph() -> CompiledGraph:
    """
    Build and compile the LegalMind AI agent graph.

    Graph flow:
    router → rag_retrieve → parallel_agents → citation → memory → synthesize → END
    """
    graph = StateGraph(AgentState)

    # Add all nodes
    graph.add_node("router", router_agent)
    graph.add_node("rag_retrieve", rag_retriever_node)
    graph.add_node("parallel_agents", parallel_agent_executor)
    graph.add_node("citation", citation_agent)
    graph.add_node("memory", memory_agent)
    graph.add_node("synthesize", response_synthesizer)

    # Define edges
    graph.set_entry_point("router")
    graph.add_edge("router", "rag_retrieve")
    graph.add_edge("rag_retrieve", "parallel_agents")
    graph.add_edge("parallel_agents", "citation")
    graph.add_edge("citation", "memory")
    graph.add_edge("memory", "synthesize")
    graph.add_edge("synthesize", END)

    compiled = graph.compile()
    logger.info("LegalMind AI agent graph compiled successfully")
    return compiled


# ─── Graph singleton ─────────────────────────────────────────
_legal_graph: Optional[CompiledGraph] = None


def get_legal_graph() -> CompiledGraph:
    """Return the cached compiled graph."""
    global _legal_graph
    if _legal_graph is None:
        _legal_graph = build_legal_graph()
    return _legal_graph


# ─── Main Entry Points ───────────────────────────────────────

@traceable(name="legal_graph_invoke")
async def run_legal_agents(
    user_query: str,
    user_id: str,
    session_id: str,
    chat_history: Optional[list[dict]] = None,
    document_text: Optional[str] = None,
) -> dict:
    """
    Run the complete agent graph for a user query (non-streaming).

    Returns:
        dict with final_response, citations, sources, metadata
    """
    graph = get_legal_graph()
    start_time = time.perf_counter()

    initial_state: AgentState = {
        "user_id": user_id,
        "session_id": session_id,
        "user_query": user_query,
        "chat_history": chat_history or [],
        "task_type": None,
        "agents_to_invoke": [],
        "intent_confidence": 0.0,
        "retrieved_docs": [],
        "relevant_laws": [],
        "relevant_cases": [],
        "legal_analysis": [],
        "research_results": [],
        "document_analysis": [],
        "drafted_content": [],
        "citations": [],
        "conversation_summary": None,
        "user_preferences": {},
        "final_response": None,
        "sources": [],
        "metadata": {"document_text": document_text or ""},
        "error": None,
        "iterations": 0,
        "model_used": settings.groq_primary_model,
        "tokens_used": 0,
        "latency_ms": 0,
    }

    final_state = await graph.ainvoke(initial_state)
    latency_ms = int((time.perf_counter() - start_time) * 1000)

    return {
        "response": final_state.get("final_response", ""),
        "citations": final_state.get("citations", []),
        "sources": final_state.get("sources", []),
        "task_type": final_state.get("task_type", ""),
        "agents_used": [a.value for a in final_state.get("agents_to_invoke", [])],
        "model_used": final_state.get("model_used", ""),
        "latency_ms": latency_ms,
        "error": final_state.get("error"),
    }


async def stream_legal_response(
    user_query: str,
    user_id: str,
    session_id: str,
    chat_history: Optional[list[dict]] = None,
    document_text: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Stream the agent response in real-time.
    First runs the graph to get context, then streams the final synthesis via Groq.
    """
    from app.prompts.legal_prompts import LEGAL_EXPERT_SYSTEM_PROMPT

    # Step 1: Run routing + RAG to get context (fast)
    graph = get_legal_graph()

    initial_state: AgentState = {
        "user_id": user_id,
        "session_id": session_id,
        "user_query": user_query,
        "chat_history": chat_history or [],
        "task_type": None,
        "agents_to_invoke": [],
        "intent_confidence": 0.0,
        "retrieved_docs": [],
        "relevant_laws": [],
        "relevant_cases": [],
        "legal_analysis": [],
        "research_results": [],
        "document_analysis": [],
        "drafted_content": [],
        "citations": [],
        "conversation_summary": None,
        "user_preferences": {},
        "final_response": None,
        "sources": [],
        "metadata": {"document_text": document_text or ""},
        "error": None,
        "iterations": 0,
        "model_used": settings.groq_primary_model,
        "tokens_used": 0,
        "latency_ms": 0,
    }

    # Run graph for routing + RAG (non-streaming portion)
    final_state = await graph.ainvoke(initial_state)

    # Step 2: Build enhanced prompt with all agent context
    context_parts = []
    if final_state.get("retrieved_docs"):
        docs_text = "\n\n".join(
            f"[{d.get('source', 'Legal Source')}]: {d.get('text', '')[:600]}"
            for d in final_state["retrieved_docs"][:4]
        )
        context_parts.append(f"RETRIEVED LEGAL CONTEXT:\n{docs_text}")

    if final_state.get("legal_analysis"):
        context_parts.append(
            "LEGAL ANALYSIS:\n" + "\n".join(final_state["legal_analysis"])
        )

    if final_state.get("research_results"):
        context_parts.append(
            "RESEARCH FINDINGS:\n" + "\n".join(final_state["research_results"])
        )

    context = "\n\n".join(context_parts)

    system_prompt = LEGAL_EXPERT_SYSTEM_PROMPT
    history = chat_history or []
    messages = [{"role": m["role"], "content": m["content"]} for m in history[-6:]]
    messages.append({
        "role": "user",
        "content": f"""
LEGAL CONTEXT:
{context if context else "Use your expertise to answer."}

USER QUESTION: {user_query}

Provide a comprehensive, accurate legal response with clear structure.
""",
    })

    # Step 3: Stream the final response via Groq
    async for chunk in groq_stream_completion(
        messages=messages,
        system_prompt=system_prompt,
        temperature=0.1,
        max_tokens=settings.groq_max_tokens,
    ):
        yield chunk

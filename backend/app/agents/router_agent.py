"""
LegalMind AI – Router Agent
Detects user intent and routes to the appropriate specialized agents.
Supports parallel execution for complex queries.
"""

import json
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from app.agents.groq_client import get_langchain_llm
from app.agents.state import AgentState, AgentType, TaskType
from app.core.logging import get_logger

logger = get_logger(__name__)

ROUTER_SYSTEM_PROMPT = """You are the routing intelligence for LegalMind AI, a specialized legal assistant system.

Analyze the user's query and determine:
1. The primary task type
2. Which specialized agents should handle the request
3. Your confidence in this routing decision

TASK TYPES:
- legal_question: General legal questions, law interpretation, rights, procedures
- legal_research: Research case law, statutes, precedents, judicial opinions
- document_analysis: Analyze uploaded documents, contracts, agreements, court orders
- document_drafting: Draft legal notices, agreements, petitions, NDAs, affidavits
- citation_generation: Generate citations, find legal references
- general: Greetings, meta-questions about the system

AGENTS:
- legal_expert: For legal questions and interpretation
- research: For case law and statute research
- document_analysis: For document review tasks
- drafting: For creating legal documents
- citation: For generating citations (always include if legal content is generated)
- memory: Always include for context continuity

RESPONSE FORMAT (JSON only, no markdown):
{
  "task_type": "<task_type>",
  "agents": ["<agent1>", "<agent2>"],
  "confidence": 0.95,
  "reasoning": "Brief explanation of routing decision"
}"""


@traceable(name="router_agent")
async def router_agent(state: AgentState) -> AgentState:
    """
    Router Agent Node.

    Analyzes the user's query and decides which agents to invoke.
    Uses fast LLM inference for low-latency routing decisions.
    """
    logger.info("Router Agent: analyzing intent", query=state["user_query"][:100])

    llm = get_langchain_llm(streaming=False, temperature=0.0, max_tokens=512)

    messages = [
        SystemMessage(content=ROUTER_SYSTEM_PROMPT),
        HumanMessage(
            content=f"Route this legal query:\n\n{state['user_query']}"
        ),
    ]

    try:
        response = await llm.ainvoke(messages)
        raw = response.content.strip()

        # Strip any markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        routing = json.loads(raw)

        task_type = TaskType(routing.get("task_type", TaskType.LEGAL_QUESTION))
        agent_names = routing.get("agents", ["legal_expert", "citation", "memory"])
        confidence = float(routing.get("confidence", 0.8))

        # Map string names to AgentType enum
        agent_map = {
            "legal_expert": AgentType.LEGAL_EXPERT,
            "research": AgentType.RESEARCH,
            "document_analysis": AgentType.DOCUMENT_ANALYSIS,
            "drafting": AgentType.DRAFTING,
            "citation": AgentType.CITATION,
            "memory": AgentType.MEMORY,
        }
        agents_to_invoke = [
            agent_map[a] for a in agent_names if a in agent_map
        ]

        # Always include memory agent
        if AgentType.MEMORY not in agents_to_invoke:
            agents_to_invoke.append(AgentType.MEMORY)

        logger.info(
            "Router decision",
            task=task_type,
            agents=[a.value for a in agents_to_invoke],
            confidence=confidence,
        )

        return {
            **state,
            "task_type": task_type,
            "agents_to_invoke": agents_to_invoke,
            "intent_confidence": confidence,
        }

    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        logger.warning("Router fallback to default routing", error=str(exc))
        # Default routing: legal expert + citation
        return {
            **state,
            "task_type": TaskType.LEGAL_QUESTION,
            "agents_to_invoke": [
                AgentType.LEGAL_EXPERT,
                AgentType.CITATION,
                AgentType.MEMORY,
            ],
            "intent_confidence": 0.5,
        }

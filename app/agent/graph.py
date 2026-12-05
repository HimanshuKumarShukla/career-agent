import logging
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent.planner import IntentPlanner, ToolPlan
from app.agent.preferences import PreferenceExtractor
from app.agent.tools import AgentTools, ToolExecution
from app.schemas.chat import ChatResponse, Intent, ToolCallRecord
from app.schemas.jobs import JobComparison, MatchExplanation
from app.schemas.preferences import CareerPreference, PreferencePatch
from app.services.memory import MemoryService

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    session_id: str
    message: str
    preferences: CareerPreference
    plan: ToolPlan
    preference_patch: PreferencePatch
    executions: list[ToolExecution]
    response_text: str
    grounded: bool
    warnings: list[str]


class CareerAgent:
    """LangGraph workflow with bounded tools and a durable-memory step."""

    def __init__(
        self,
        memory: MemoryService,
        tools: AgentTools,
        planner: IntentPlanner,
        extractor: PreferenceExtractor,
    ) -> None:
        self.memory = memory
        self.tools = tools
        self.planner = planner
        self.extractor = extractor
        self.graph = self._build_graph()

    def _build_graph(self):  # type annotation omitted: compiled graph type is internal
        workflow = StateGraph(AgentState)
        workflow.add_node("load_memory", self._load_memory)
        workflow.add_node("plan", self._plan)
        workflow.add_node("extract_preferences", self._extract_preferences)
        workflow.add_node("execute", self._execute)
        workflow.add_node("compose", self._compose)
        workflow.add_edge(START, "load_memory")
        workflow.add_edge("load_memory", "plan")
        workflow.add_edge("plan", "extract_preferences")
        workflow.add_edge("extract_preferences", "execute")
        workflow.add_edge("execute", "compose")
        workflow.add_edge("compose", END)
        return workflow.compile()

    async def run(self, message: str, session_id: str | None = None) -> ChatResponse:
        actual_session_id = session_id or await self.memory.create_session()
        final: AgentState = await self.graph.ainvoke(
            {"session_id": actual_session_id, "message": message, "executions": []}
        )
        executions = final.get("executions", [])
        jobs = self._unique_jobs(executions)
        response = ChatResponse(
            session_id=actual_session_id,
            message=final["response_text"],
            intent=final["plan"].intent,
            tools=[
                ToolCallRecord(
                    name=item.name,
                    success=item.success,
                    arguments=item.arguments,
                    error=item.error,
                )
                for item in executions
            ],
            jobs=jobs,
            preferences=final["preferences"],
            grounded=final.get("grounded", False),
            warnings=final.get("warnings", []),
        )
        await self.memory.append_event(
            actual_session_id,
            "assistant",
            response.message,
            metadata={
                "intent": response.intent.value,
                "tools": [item.model_dump(mode="json") for item in response.tools],
                "grounded": response.grounded,
            },
        )
        return response

    async def _load_memory(self, state: AgentState) -> dict[str, Any]:
        preferences = await self.memory.get_preferences(state["session_id"])
        await self.memory.append_event(state["session_id"], "user", state["message"])
        return {"preferences": preferences}

    async def _plan(self, state: AgentState) -> dict[str, Any]:
        plan = await self.planner.plan(state["message"], state["preferences"])
        return {"plan": plan}

    async def _extract_preferences(self, state: AgentState) -> dict[str, Any]:
        patch = await self.extractor.extract(state["message"])
        executions = list(state.get("executions", []))
        preferences = state["preferences"]
        if not patch.is_empty():
            execution = await self.tools.update_preferences(state["session_id"], patch)
            executions.append(execution)
            preferences = execution.data
        return {
            "preference_patch": patch,
            "preferences": preferences,
            "executions": executions,
        }

    async def _execute(self, state: AgentState) -> dict[str, Any]:
        plan = state["plan"]
        executions = list(state.get("executions", []))
        try:
            execution = await self._dispatch(state)
            if execution is not None:
                executions.append(execution)
        except Exception as exc:
            logger.exception("Tool %s failed", plan.intent.value)
            executions.append(
                ToolExecution(
                    name=plan.intent.value,
                    arguments=plan.arguments,
                    success=False,
                    error=f"The tool could not complete: {type(exc).__name__}",
                )
            )
        return {"executions": executions}

    async def _dispatch(self, state: AgentState) -> ToolExecution | None:
        plan = state["plan"]
        preferences = state["preferences"]
        if plan.intent == Intent.SEARCH_JOBS:
            return await self.tools.search_jobs(
                str(plan.arguments.get("query") or state["message"]), preferences
            )
        if plan.intent == Intent.RECOMMEND_JOBS:
            return await self.tools.recommend_jobs(preferences)
        if plan.intent == Intent.SAVE_JOB:
            return await self.tools.save_job(
                state["session_id"], str(plan.arguments.get("job_id", ""))
            )
        if plan.intent == Intent.COMPARE_JOBS:
            job_ids = plan.arguments.get("job_ids", [])
            return await self.tools.compare_jobs(
                [str(item) for item in job_ids] if isinstance(job_ids, list) else [], preferences
            )
        if plan.intent == Intent.EXPLAIN_MATCH:
            return await self.tools.explain_match(
                str(plan.arguments.get("job_id", "")), preferences
            )
        if plan.intent == Intent.UPDATE_PREFERENCES:
            if state["preference_patch"].is_empty():
                return ToolExecution(
                    name="update_preferences",
                    arguments={},
                    success=False,
                    error="No explicit preference was found to store.",
                )
            return None
        return None

    async def _compose(self, state: AgentState) -> dict[str, Any]:
        plan = state["plan"]
        executions = state.get("executions", [])
        main = next((item for item in reversed(executions) if item.name == plan.intent.value), None)
        warnings = [warning for item in executions for warning in item.warnings]

        if main is not None and not main.success:
            text = main.error or "I could not complete that request."
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if plan.intent in {Intent.SEARCH_JOBS, Intent.RECOMMEND_JOBS} and main:
            label = "recommendations" if plan.intent == Intent.RECOMMEND_JOBS else "jobs"
            if not main.jobs:
                text = f"I found no {label} matching the current filters."
            else:
                lines = [f"I found {len(main.jobs)} {label}:"]
                for job in main.jobs[:5]:
                    score = f" — match {job.score:.0%}" if job.score is not None else ""
                    lines.append(
                        f"- {job.id}: {job.title} at {job.company} ({job.location}){score}"
                    )
                if main.source == "sample_catalog":
                    lines.append("These are local sample records, not live openings.")
                text = "\n".join(lines)
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if plan.intent == Intent.SAVE_JOB and main:
            job = main.jobs[0]
            already_saved = bool(main.data.get("already_saved"))
            text = (
                f"{job.id} was already in your saved jobs."
                if already_saved
                else f"Saved {job.title} at {job.company}."
            )
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if plan.intent == Intent.COMPARE_JOBS and main:
            comparison: JobComparison = main.data
            lines = [
                f"- {job.id}: {job.title} at {job.company}; "
                f"{job.location}; {'remote' if job.remote else 'not marked remote'}"
                for job in comparison.jobs
            ]
            text = "Comparison:\n" + "\n".join(lines) + "\n" + comparison.recommendation
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if plan.intent == Intent.EXPLAIN_MATCH and main:
            explanation: MatchExplanation = main.data
            reasons = "; ".join(explanation.reasons)
            text = f"Computed match: {explanation.score:.0%}. Evidence: {reasons}."
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if plan.intent == Intent.UPDATE_PREFERENCES:
            stored = state["preference_patch"].model_dump(mode="json", exclude_none=True)
            text = f"Saved these preferences: {stored}."
            return {"response_text": text, "grounded": True, "warnings": warnings}

        if not state["preference_patch"].is_empty():
            return {
                "response_text": (
                    "I saved the career preferences you shared. Ask me to search or recommend "
                    "jobs when you are ready."
                ),
                "grounded": True,
                "warnings": warnings,
            }
        return {
            "response_text": (
                "I can search and recommend jobs, remember career preferences, save or compare "
                "job IDs, and explain a computed match."
            ),
            "grounded": False,
            "warnings": warnings,
        }

    @staticmethod
    def _unique_jobs(executions: list[ToolExecution]):
        by_id = {job.id: job for execution in executions for job in execution.jobs}
        return list(by_id.values())

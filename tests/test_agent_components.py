import httpx

from app.agent.planner import IntentPlanner
from app.agent.preferences import PreferenceExtractor
from app.integrations.career_match import CareerMatchGateway, RestCareerMatchClient
from app.schemas.chat import Intent
from app.schemas.jobs import SearchJobsRequest


def test_deterministic_tool_selection() -> None:
    assert (
        IntentPlanner.plan_deterministically("compare sample-ai-002 vs sample-backend-001").intent
        == Intent.COMPARE_JOBS
    )
    assert IntentPlanner.plan_deterministically("show me Python jobs").intent == Intent.SEARCH_JOBS
    assert IntentPlanner.plan_deterministically("save sample-ai-002").intent == Intent.SAVE_JOB


def test_structured_preference_extraction() -> None:
    patch = PreferenceExtractor.extract_deterministically(
        "I prefer remote AI engineer internships in Hyderabad using Python and SQL"
    )
    assert patch.remote_preference == "remote"
    assert patch.target_roles == ["AI Engineer"]
    assert set(patch.skills or []) == {"Python", "SQL"}
    assert patch.preferred_locations == ["Hyderabad"]


async def test_remote_failure_degrades_to_labelled_sample_catalog() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, request=request)

    remote = RestCareerMatchClient(
        "http://engine", max_retries=0, transport=httpx.MockTransport(handler)
    )
    gateway = CareerMatchGateway(remote, allow_fallback=True)
    result = await gateway.search(SearchJobsRequest(query="LangGraph"))
    await gateway.close()
    assert result.source == "sample_catalog"
    assert result.degraded is True
    assert result.warnings

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.agent.planner import IntentPlanner
from app.agent.preferences import PreferenceExtractor
from app.integrations.career_match import SampleCatalogClient
from app.integrations.sample_jobs import SAMPLE_JOBS
from app.schemas.jobs import SearchJobsRequest
from app.schemas.preferences import PreferencePatch

DATASET_DIR = Path(__file__).parent / "datasets"


@dataclass(slots=True)
class EvaluationResult:
    metric: str
    passed: int
    total: int

    @property
    def score(self) -> float:
        return self.passed / self.total if self.total else 0.0


def read_jsonl(name: str) -> list[dict[str, Any]]:
    path = DATASET_DIR / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


async def evaluate_tool_selection() -> EvaluationResult:
    cases = read_jsonl("tool_selection.jsonl")
    passed = sum(
        IntentPlanner.plan_deterministically(case["message"]).intent.value
        == case["expected_intent"]
        for case in cases
    )
    return EvaluationResult("tool_selection_accuracy", passed, len(cases))


async def evaluate_preferences() -> list[EvaluationResult]:
    cases = read_jsonl("preferences.jsonl")
    exact_fields = 0
    total_fields = 0
    valid_outputs = 0
    for case in cases:
        try:
            patch = PreferenceExtractor.extract_deterministically(case["message"])
            PreferencePatch.model_validate(patch.model_dump())
            valid_outputs += 1
        except Exception:
            continue
        actual = patch.model_dump(mode="json", exclude_none=True)
        for field, expected in case["expected"].items():
            total_fields += 1
            value = actual.get(field)
            exact_fields += value == expected or (
                isinstance(value, list)
                and isinstance(expected, list)
                and set(value) == set(expected)
            )
    return [
        EvaluationResult("preference_field_accuracy", exact_fields, total_fields),
        EvaluationResult("structured_output_validity", valid_outputs, len(cases)),
    ]


async def evaluate_retrieval() -> list[EvaluationResult]:
    provider = SampleCatalogClient()
    cases = read_jsonl("retrieval.jsonl")
    relevant = 0
    expected_total = 0
    known_ids = {job.id for job in SAMPLE_JOBS}
    grounded = 0
    returned = 0
    for case in cases:
        result = await provider.search(SearchJobsRequest(query=case["query"], limit=50))
        actual_ids = {job.id for job in result.jobs}
        expected_ids = set(case["expected_ids"])
        relevant += len(actual_ids & expected_ids)
        expected_total += len(expected_ids)
        grounded += sum(job.id in known_ids for job in result.jobs)
        returned += len(result.jobs)
    return [
        EvaluationResult("retrieval_expected_id_recall", relevant, expected_total),
        EvaluationResult("retrieval_grounded_id_rate", grounded, returned),
    ]


async def run_evaluation() -> list[EvaluationResult]:
    results = [await evaluate_tool_selection()]
    results.extend(await evaluate_preferences())
    results.extend(await evaluate_retrieval())
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic CareerPilot evaluations")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    results = asyncio.run(run_evaluation())
    if args.json:
        print(json.dumps([{**asdict(item), "score": item.score} for item in results], indent=2))
    else:
        for item in results:
            print(f"{item.metric}: {item.score:.1%} ({item.passed}/{item.total})")


if __name__ == "__main__":
    main()

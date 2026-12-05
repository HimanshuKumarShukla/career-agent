from evaluation.run import run_evaluation


async def test_offline_evaluation_framework_executes() -> None:
    results = await run_evaluation()
    by_metric = {result.metric: result for result in results}
    assert by_metric["structured_output_validity"].score == 1.0
    assert by_metric["retrieval_grounded_id_rate"].score == 1.0
    assert by_metric["tool_selection_accuracy"].score >= 0.85

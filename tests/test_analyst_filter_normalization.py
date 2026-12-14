from agent.analyst.filter_normalization import normalize_filter_conditions


def test_normalizes_simple_column_literal_comparison_without_evaluating_it():
    draft = {"steps": [{"operation": {"type": "filter", "condition": "status == 'paid'"}}]}
    normalize_filter_conditions(draft)
    assert draft["steps"][0]["operation"]["condition"] == {"eq": [{"col": "status"}, {"lit": "paid"}]}


def test_does_not_infer_unsupported_expression():
    draft = {"steps": [{"operation": {"type": "filter", "condition": "dangerous_call() == 1"}}]}
    normalize_filter_conditions(draft)
    assert draft["steps"][0]["operation"]["condition"] == "dangerous_call() == 1"

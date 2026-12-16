from agent.pipeline_formal_model import formalize_pipeline
from pipeline_spec.models import PipelineSpecification


def test_parallel_reads_remain_independent_and_join_requires_both():
    pipeline = PipelineSpecification.model_validate(
        {
            "metadata": {"id": "test", "name": "test"},
            "sources": [
                {"id": "a", "name": "a", "format": "csv", "location": "a.csv"},
                {"id": "b", "name": "b", "format": "csv", "location": "b.csv"},
            ],
            "steps": [
                {
                    "id": "read_a",
                    "name": "read a",
                    "inputs": [],
                    "operation": {"type": "read", "source_id": "a"},
                },
                {
                    "id": "read_b",
                    "name": "read b",
                    "inputs": [],
                    "operation": {"type": "read", "source_id": "b"},
                },
                {
                    "id": "join",
                    "name": "join",
                    "inputs": ["read_a", "read_b"],
                    "operation": {
                        "type": "join",
                        "right_input": "read_b",
                        "join_type": "inner",
                        "on": ["id"],
                    },
                },
            ],
            "sinks": [
                {
                    "id": "out",
                    "name": "out",
                    "from_step": "join",
                    "format": "parquet",
                    "location": "out",
                    "save_mode": "overwrite",
                }
            ],
        }
    )
    model = formalize_pipeline(pipeline)
    assert model["transitions"][0]["guard"] == {"eq": [{"var": "step1"}, False]}
    assert model["transitions"][1]["guard"] == {"eq": [{"var": "step2"}, False]}
    assert model["transitions"][2]["guard"] == {
        "and": [
            {"eq": [{"var": "step3"}, False]},
            {"eq": [{"var": "step1"}, True]},
            {"eq": [{"var": "step2"}, True]},
        ]
    }
    from compiler.formal_check.src.services.checker import check_model

    result = check_model(model, timeout=30)
    assert len(result["parsed"]) == 2, result
    assert all(item["status"] == "PROPERTY_HOLDS" for item in result["parsed"])

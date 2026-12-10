import json
from pathlib import Path

import pytest
from agent.process_graph import ProcessGraph, ProcessTransition


def test_process_graph_accepts_alternative_branches():
    graph = ProcessGraph(
        states=["uploaded", "valid", "invalid"],
        transitions=[
            ProcessTransition(source="uploaded", target="valid", condition="valid"),
            ProcessTransition(source="uploaded", target="invalid", condition="invalid"),
        ],
    )
    assert graph.states == ["uploaded", "valid", "invalid"]


def test_process_graph_rejects_merging_branches():
    with pytest.raises(ValueError, match="слияни"):
        ProcessGraph(
            states=["a", "b", "c", "d"],
            transitions=[
                ProcessTransition(source="a", target="b"),
                ProcessTransition(source="a", target="c"),
                ProcessTransition(source="b", target="d"),
                ProcessTransition(source="c", target="d"),
            ],
        )


def test_process_graph_rejects_cycles():
    with pytest.raises(ValueError, match="цикл"):
        ProcessGraph(
            states=["a", "b"],
            transitions=[
                ProcessTransition(source="a", target="b"),
                ProcessTransition(source="b", target="a"),
            ],
        )


def test_process_graph_rejects_two_initial_states():
    with pytest.raises(ValueError, match="одно начальное состояние"):
        ProcessGraph(
            states=["start_a", "end_a", "start_b", "end_b"],
            transitions=[
                ProcessTransition(source="start_a", target="end_a"),
                ProcessTransition(source="start_b", target="end_b"),
            ],
        )


def test_process_graph_rejects_unknown_state():
    with pytest.raises(ValueError, match="неизвестн"):
        ProcessGraph(states=["a"], transitions=[ProcessTransition(source="a", target="b")])


def test_process_graph_validation_api_distinguishes_valid_and_invalid():
    from api.app import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    valid = {
        "states": ["id", "check", "duplicate", "load", "valid", "invalid"],
        "transitions": [
            {"source": "id", "target": "check"},
            {"source": "check", "target": "duplicate", "condition": "already loaded"},
            {"source": "check", "target": "load", "condition": "new file"},
            {"source": "load", "target": "valid", "condition": "valid"},
            {"source": "load", "target": "invalid", "condition": "invalid"},
        ],
    }
    response = client.post("/api/v1/process-graphs/validate", json=valid)
    assert response.status_code == 200
    assert response.json()["valid"] is True
    valid["transitions"].append({"source": "invalid", "target": "duplicate"})
    response = client.post("/api/v1/process-graphs/validate", json=valid)
    assert response.status_code == 422
    assert "слияни" in response.text


def test_teacher_file_ingestion_example_obeys_process_rules():
    example = Path(__file__).resolve().parents[1] / "examples/file-ingestion/process-graph.json"
    graph = ProcessGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    assert len(graph.states) == 7
    assert len(graph.transitions) == 6

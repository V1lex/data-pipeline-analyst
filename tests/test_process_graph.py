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


def test_process_graph_rejects_unknown_state():
    with pytest.raises(ValueError, match="неизвестн"):
        ProcessGraph(states=["a"], transitions=[ProcessTransition(source="a", target="b")])

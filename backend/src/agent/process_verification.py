"""Validate and send process formal models to the existing TLC checker."""

import os

from compiler.formal_check.src.services.checker import check_model

from agent.process_graph import ProcessGraph


def build_process_model(graph: ProcessGraph) -> dict:
    state_ids = {name: f"S{index}" for index, name in enumerate(graph.states, start=1)}
    sources = {edge.source for edge in graph.transitions}
    targets = {edge.target for edge in graph.transitions}
    initial = next(state for state in graph.states if state not in targets)
    terminal_ids = [state_id for state, state_id in state_ids.items() if state not in sources]

    return {
        "variables": [{"name": "stage", "type": "enum", "values": list(state_ids.values())}],
        "initial": {"stage": state_ids[initial]},
        # Descriptions of branch conditions are labels. TLC explores each alternative.
        "transitions": [
            {
                "name": f"Step{index}",
                "guard": {"eq": [{"var": "stage"}, state_ids[edge.source]]},
                "effects": [{"set": ["stage", state_ids[edge.target]]}],
            }
            for index, edge in enumerate(graph.transitions, start=1)
        ],
        "properties": [
            {
                "id": "NoEarlyDeadlock",
                "type": "deadlock_free",
                "expression": {"in": [{"var": "stage"}, terminal_ids]},
            },
            *(
                {
                    "id": f"Reach{state_id}",
                    "type": "reachable",
                    "expression": {"eq": [{"var": "stage"}, state_id]},
                }
                for state_id in terminal_ids
            ),
        ],
    }


def verify_formal_model(formal_model: dict) -> dict:
    """Pass the agent-authored formal_check JSON through without rebuilding it."""
    result = check_model(formal_model, timeout=float(os.getenv("TLC_TIMEOUT", "30")))
    if result.get("validation", {}).get("status") == "MODEL_INVALID":
        return {"engine": "TLC", "status": "MODEL_INVALID"}
    runner = result.get("runner") or {}
    outputs = runner.get("outputs") or []
    parsed = result.get("parsed") or []
    if any(output.get("status") == "timeout" for output in outputs):
        return {"engine": "TLC", "status": "TIMEOUT"}
    if any(output.get("status") == "state_limit_reached" for output in outputs):
        return {"engine": "TLC", "status": "STATE_LIMIT_REACHED"}
    if (
        not outputs
        or len(parsed) != len(outputs)
        or any(output.get("status") != "success" for output in outputs)
    ):
        return {"engine": "TLC", "status": "INFRASTRUCTURE_ERROR"}
    result = next(
        (item for item in parsed if item.get("status") != "PROPERTY_HOLDS"),
        {"status": "PROPERTY_HOLDS"},
    )
    verification = {"engine": "TLC", "status": result["status"]}
    if result.get("property_id"):
        verification["property_id"] = result["property_id"]
    if result.get("counterexample"):
        verification["counterexample"] = result["counterexample"]
    statistics = next((item.get("statistics") for item in parsed if item.get("statistics")), None)
    if statistics:
        verification["statistics"] = statistics
    return verification


def verify_process(graph: ProcessGraph) -> dict:
    """Compatibility adapter for callers that still provide a process graph."""
    verification = verify_formal_model(build_process_model(graph))
    if verification["status"] == "PROPERTY_UNREACHABLE":
        for index, state in enumerate(graph.states, start=1):
            if verification.get("property_id") == f"ReachS{index}":
                verification["unreachable_state"] = state
                break
    return verification

"""Translate a process DAG into a standalone model for the existing TLC checker."""

import os

from agent.process_graph import ProcessGraph
from compiler.formal_check.src.services.checker import aggregate_verification, check_model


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


def verify_process(graph: ProcessGraph) -> dict:
    result = aggregate_verification(
        check_model(build_process_model(graph), timeout=float(os.getenv("TLC_TIMEOUT", "30")))
    )
    verification = {"engine": "TLC", "status": result["status"]}
    if result["status"] == "PROPERTY_UNREACHABLE":
        for index, state in enumerate(graph.states, start=1):
            if result.get("property_id") == f"ReachS{index}":
                verification["unreachable_state"] = state
                break
    return verification

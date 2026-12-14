"""Build a finite dependency model directly from a validated data pipeline DAG."""

from pipeline_spec.models.operations import JoinOperation, UnionOperation


def formalize_pipeline(specification):
    specification.get_topological_order()
    steps = specification.steps
    variables = {step.id: f"step{index}" for index, step in enumerate(steps, 1)}
    transitions = []
    for index, step in enumerate(steps, 1):
        dependencies = set(step.inputs) | set(step.depends_on)
        if isinstance(step.operation, JoinOperation):
            dependencies.add(step.operation.right_input)
        elif isinstance(step.operation, UnionOperation):
            dependencies.update(step.operation.other_inputs)
        guards = [{"eq": [{"var": variables[step.id]}, False]}]
        guards.extend(
            {"eq": [{"var": variables[dep]}, True]} for dep in variables if dep in dependencies
        )
        transitions.append(
            {
                "name": f"Step{index}",
                "guard": guards[0] if len(guards) == 1 else {"and": guards},
                "effects": [{"set": [variables[step.id], True]}],
            }
        )
    completed = [{"eq": [{"var": name}, True]} for name in variables.values()]
    final = completed[0] if len(completed) == 1 else {"and": completed}
    return {
        "variables": [{"name": name, "type": "boolean"} for name in variables.values()],
        "initial": {name: False for name in variables.values()},
        "transitions": transitions,
        "properties": [
            {"id": "NoEarlyDeadlock", "type": "deadlock_free", "expression": final},
            {"id": "AllStepsReachable", "type": "reachable", "expression": final},
        ],
    }

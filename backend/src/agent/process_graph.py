"""Structural rules for process states, separate from data pipeline dependencies."""

from collections import defaultdict, deque

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProcessTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    condition: str | None = None


class ProcessGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    states: list[str] = Field(min_length=1)
    transitions: list[ProcessTransition]

    @model_validator(mode="after")
    def validate_structure(self):
        if any(not state.strip() for state in self.states) or len(set(self.states)) != len(
            self.states
        ):
            raise ValueError("Состояния должны иметь уникальные непустые имена")
        states = set(self.states)
        predecessors: dict[str, set[str]] = defaultdict(set)
        successors: dict[str, set[str]] = defaultdict(set)
        for transition in self.transitions:
            if transition.source not in states or transition.target not in states:
                raise ValueError("Переход ссылается на неизвестное состояние")
            predecessors[transition.target].add(transition.source)
            successors[transition.source].add(transition.target)

        indegree = {state: len(predecessors[state]) for state in self.states}
        roots = [state for state in self.states if not indegree[state]]
        queue = deque(roots)
        visited = 0
        while queue:
            state = queue.popleft()
            visited += 1
            for target in successors[state]:
                indegree[target] -= 1
                if indegree[target] == 0:
                    queue.append(target)
        if visited != len(self.states):
            raise ValueError("В схеме обнаружен цикл")
        if any(len(parents) > 1 for parents in predecessors.values()):
            raise ValueError("В схеме обнаружено слияние веток")
        if len(roots) != 1:
            raise ValueError("В схеме должно быть одно начальное состояние")
        return self

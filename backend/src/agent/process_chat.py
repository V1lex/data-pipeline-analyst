"""Turn a process description into a structurally checked graph."""

import json

from pipeline_generator.errors import PipelineError
from pydantic import ValidationError

from agent.process_graph import ProcessGraph

PROCESS_COMMAND = "/процесс"
SYSTEM = (
    "Преобразуй описание процесса в JSON-граф состояний и переходов по схеме ниже. "
    "Сохрани описанные состояния, направления и условия. Не исправляй циклы и слияния, "
    "не добавляй переходы от себя. Верни только JSON.\n"
    + json.dumps(ProcessGraph.model_json_schema(), ensure_ascii=False)
)


def process_description(content: str) -> str | None:
    parts = content.split(maxsplit=1)
    if not parts or parts[0].casefold() != PROCESS_COMMAND:
        return None
    return parts[1] if len(parts) == 2 else ""


def check_process(client, description: str) -> dict:
    if not description:
        return {
            "message": "После /процесс опишите состояния и переходы, которые хотите проверить.",
            "valid": None,
        }

    raw = client.generate_json(SYSTEM, description)
    try:
        graph = ProcessGraph.model_validate_json(raw)
    except ValidationError as error:
        for issue in error.errors(include_input=False, include_url=False):
            if issue["type"] == "value_error" and not issue["loc"]:
                reason = issue["ctx"]["error"]
                return {"message": f"Схема процесса отклонена. {reason}.", "valid": False}
        raise PipelineError(
            "LLM_INVALID_RESPONSE", "Модель вернула граф в неверном формате. Повторите запрос."
        ) from None

    transitions = []
    for transition in graph.transitions:
        condition = f" ({transition.condition})" if transition.condition else ""
        transitions.append(f"{transition.source} → {transition.target}{condition}")
    lines = ["Схема прошла структурную проверку.", "Состояния — " + ", ".join(graph.states)]
    lines.extend(transitions)
    return {"message": "\n".join(lines), "valid": True, "graph": graph.model_dump(mode="json")}

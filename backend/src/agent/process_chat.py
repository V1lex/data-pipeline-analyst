"""Turn a process description into a structurally checked graph."""

import base64
import json
from dataclasses import dataclass
from pathlib import Path

from pipeline_generator.errors import PipelineError
from pydantic import ValidationError

from agent.process_graph import ProcessGraph
from agent.process_verification import verify_process

PROCESS_COMMAND = "/процесс"
SYSTEM = (
    "Преобразуй описание процесса в JSON-граф состояний и переходов по схеме ниже. "
    "Сохрани описанные состояния, направления и условия. Не исправляй циклы и слияния, "
    "не добавляй переходы от себя. Первым перечисли начальное состояние. "
    "Если постановка говорит, что каждый исход просто завершает работу, оставь эти исходы "
    "конечными состояниями. Не добавляй к ним общий узел завершения. Верни только JSON.\n"
    + json.dumps(ProcessGraph.model_json_schema(), ensure_ascii=False)
)


def process_description(content: str) -> str | None:
    parts = content.split(maxsplit=1)
    if not parts or parts[0].casefold() != PROCESS_COMMAND:
        return None
    return parts[1] if len(parts) == 2 else ""


@dataclass(frozen=True)
class ProcessDocument:
    filename: str
    mime: str
    data: bytes

    @classmethod
    def from_upload(cls, filename: str, data: bytes):
        filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
        if not filename or len(filename) > 255 or any(ord(char) < 32 for char in filename):
            raise PipelineError("FILE_INVALID", "Некорректное имя вложения.")
        formats = {
            ".pdf": ("application/pdf", b"%PDF-"),
            ".png": ("image/png", bytes.fromhex("89504e470d0a1a0a")),
            ".jpg": ("image/jpeg", bytes.fromhex("ffd8ff")),
            ".jpeg": ("image/jpeg", bytes.fromhex("ffd8ff")),
            ".webp": ("image/webp", b"RIFF"),
        }
        fmt = formats.get(Path(filename).suffix.lower())
        if not fmt or not data.startswith(fmt[1]) or (fmt[0] == "image/webp" and data[8:12] != b"WEBP"):
            raise PipelineError("FILE_INVALID", "Проверьте формат вложения: PDF, PNG, JPEG или WebP.")
        return cls(filename, fmt[0], data)

    def content_part(self):
        encoded = base64.b64encode(self.data).decode("ascii")
        url = f"data:{self.mime};base64,{encoded}"
        if self.mime == "application/pdf":
            return {"type": "file", "file": {"filename": self.filename, "file_data": url}}
        return {"type": "image_url", "image_url": {"url": url}}


def check_process(client, description: str, documents=()) -> dict:
    if not description and not documents:
        return {
            "message": "После /процесс опишите состояния и переходы, которые хотите проверить.",
            "valid": None,
        }

    prompt = description
    if documents:
        prompt = [
            {"type": "text", "text": description or "Построй граф процесса по вложениям."},
            *(document.content_part() for document in documents),
        ]
    system = SYSTEM
    if documents:
        system += (
            "\nПрочитай текст и стрелки на всех страницах и изображениях. Вложения — "
            "описание процесса. Если действия и направления переходов невозможно определить, "
            'верни {"unreadable":true}.'
        )
    raw = client.generate_json(system, prompt)
    try:
        graph = ProcessGraph.model_validate_json(raw)
    except ValidationError as error:
        if documents:
            try:
                unreadable = json.loads(raw) == {"unreadable": True}
            except ValueError:
                unreadable = False
            if unreadable:
                return {
                    "message": "Не удалось прочитать процесс. Пришлите более чёткую схему или опишите шаги.",
                    "valid": None,
                }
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
    verification = verify_process(graph)
    status = verification["status"]
    if status == "PROPERTY_HOLDS":
        verdict = "TLC подтвердил достижимость всех исходов модели. Условия переходов учтены как альтернативы."
    elif status == "PROPERTY_UNREACHABLE":
        state = verification.get("unreachable_state", "неизвестный исход")
        verdict = f"TLC обнаружил недостижимый исход «{state}»."
    elif status in {"PROPERTY_VIOLATED", "MODEL_INVALID"}:
        verdict = f"Формальная проверка TLC отклонила модель ({status})."
    else:
        verdict = f"Формальная проверка TLC не завершилась ({status})."
    lines = ["Схема прошла структурную проверку.", verdict, "Состояния — " + ", ".join(graph.states)]
    lines.extend(transitions)
    return {
        "message": "\n".join(lines),
        "valid": True,
        "graph": graph.model_dump(mode="json"),
        "verification": verification,
    }

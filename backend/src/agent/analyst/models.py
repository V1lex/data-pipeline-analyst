from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from agent.analyst.completeness.models import DraftParameter


class Role(StrEnum):
    USER = "user"
    MODEL = "model"
    SYSTEM = "system"


class QuestionCategory(StrEnum):
    SOURCES = "sources"  # Источники данных, форматы, пути
    FIELDS = "fields"  # Необходимые поля и типы
    FORMULA = "formula"  # Формулы и логика вычислений
    BUSINESS_RULES = "business_rules"  # Фильтры, исключения, условия
    SINKS = "sinks"  # Целевое назначение, формат и режим сохранения
    GENERAL = "general"  # Прочие уточнения


class ChatMessage(BaseModel):
    role: Role
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)


class ClarificationQuestion(BaseModel):
    step_id: str | None = None
    field_name: str | None = None
    value: Any = None
    category: QuestionCategory = Field(description="Категория уточнения")
    question: str = Field(description="Текст уточняющего вопроса")
    suggestion: str | None = Field(
        default=None,
        description="Предложение или вариант по умолчанию от аналитика (для согласования)",
    )


class AnalystResponse(BaseModel):
    process_graph: dict[str, Any] | None = Field(
        default=None,
        description="Граф процесса со states и transitions, если пользователь описал процесс",
    )
    formal_model: dict[str, Any] | None = Field(
        default=None,
        description="Полная сырая JSON-модель для formal_check: variables, initial, transitions и properties",
    )
    parameter_updates: list[DraftParameter] = Field(
        default_factory=list,
        description="Типизированные изменения параметров. Явный ответ пользователя: user_explicit; новое предложение: agent_suggestion. Сохраняй step_id, field_name и текущую revision.",
    )
    draft: dict[str, Any] | None = Field(
        default=None,
        description="Полный актуальный структурированный черновик: sources, steps, sinks. Сохраняй стабильные ID и все явно указанные значения; неизвестное оставляй пустым.",
    )
    message: str = Field(
        description="Текстовый ответ пользователю в вежливом и профессиональном тоне"
    )
    is_complete: bool = Field(
        description="True, если всех данных достаточно для формирования спецификации; False, если требуются уточнения"
    )
    clarification_questions: list[ClarificationQuestion] = Field(
        default_factory=list,
        description="Список уточняющих вопросов, если информации недостаточно",
    )
    identified_sources: list[str] = Field(
        default_factory=list,
        description="Список источников данных, которые удалось идентифицировать из диалога",
    )
    identified_operations: list[str] = Field(
        default_factory=list,
        description="Список операций обработки (read, filter, join, aggregate, write и др.), упомянутых в диалоге",
    )
    business_goals: str | None = Field(
        default=None,
        description="Кратко сформулированная бизнес-цель запроса",
    )

    @field_validator("draft")
    @classmethod
    def validate_draft_structure(cls, draft):
        if draft is None:
            return draft
        for collection in ("sources", "steps", "sinks"):
            items = draft.get(collection)
            if not isinstance(items, list):
                raise ValueError(f"draft.{collection} must be a list")
            ids = []
            for item in items:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get("id"), str)
                    or not item["id"].strip()
                ):
                    raise ValueError(f"draft.{collection} must contain objects with string ids")
                ids.append(item["id"])
                if (
                    collection == "steps"
                    and "operation" in item
                    and not isinstance(item["operation"], dict)
                ):
                    raise ValueError("draft.steps.operation must be an object")
            if len(ids) != len(set(ids)):
                raise ValueError(f"draft.{collection} ids must be unique")
        return draft

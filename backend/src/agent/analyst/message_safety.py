"""Keep code drafts out of the verified artifact workflow."""

import re

_CODE_BLOCK = re.compile(r"```(?:python|py|pyspark)?[ \t]*\n[\s\S]*?```", re.IGNORECASE)


def prepare_analyst_message(message: str) -> str:
    message, count = _CODE_BLOCK.subn("", message)
    if not count and re.search(r"(?m)^\s*(?:from\s+pyspark(?:\.|\s)|import\s+pyspark\b)", message):
        match = re.search(r"(?m)^\s*(?:import\s+\w+|from\s+\w+\s+import\s+)", message)
        if match:
            message, count = message[:match.start()], 1
    if not count:
        return message
    return message.rstrip() + (
        "\n\nКод готовится после согласования спецификации: откройте «Схема», "
        "затем выберите «Подготовить к проверке», «Согласовать», «Проверить модель» "
        "и «Получить код»."
    )

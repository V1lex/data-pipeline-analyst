from agent.analyst.message_safety import prepare_analyst_message


def test_analyst_does_not_issue_unreviewed_code_in_chat():
    message = "Черновик готов.\n\n```python\nprint('hello')\n```"
    result = prepare_analyst_message(message)
    assert "print(" not in result
    assert "Проверить модель" in result
    assert "Получить код" in result


def test_non_code_discussion_remains_unchanged():
    message = "План: загрузить файлы и сгруппировать по городу."
    assert prepare_analyst_message(message) == message


def test_analyst_does_not_issue_unfenced_pyspark():
    message = "Готово:\nimport sys\nfrom pyspark.sql import SparkSession\nprint(1)"
    assert "print(1)" not in prepare_analyst_message(message)

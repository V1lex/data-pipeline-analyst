from unittest.mock import Mock
from uuid import uuid4

from agent.analyst.models import AnalystResponse
from agent.workflow import AnalystWorkflow


def test_process_description_builds_and_saves_verified_graph_in_same_conversation(monkeypatch):
    graph = {
        "states": ["Получить ID", "Проверить", "Загрузить", "Успех", "Ошибка", "Завершить"],
        "transitions": [
            {"source": "Получить ID", "target": "Проверить"},
            {"source": "Проверить", "target": "Успех", "condition": "уже загружен"},
            {"source": "Проверить", "target": "Загрузить", "condition": "новый файл"},
            {"source": "Загрузить", "target": "Успех", "condition": "валиден"},
            {"source": "Загрузить", "target": "Ошибка", "condition": "невалиден"},
            {"source": "Успех", "target": "Завершить"},
            {"source": "Ошибка", "target": "Завершить"},
        ],
    }
    repository, client = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    repository.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(
        message="Построил схему.", is_complete=False, process_graph=graph
    )
    monkeypatch.setattr("agent.process_verification.verify_process", lambda graph: {"engine": "TLC", "status": "PROPERTY_HOLDS"})
    project_id = uuid4()
    result = AnalystWorkflow(repository, client, Mock()).send(
        project_id, "Построй процесс загрузки файла с проверкой повторной загрузки и валидацией"
    )
    saved = repository.commit_dialogue.call_args.args[2]
    assert saved["process_graph"]["transitions"][1]["condition"] == "уже загружен"
    assert saved["process_verification"]["status"] == "PROPERTY_HOLDS"
    assert "TLC" in result["response"]["message"]
    repository.commit_dialogue.assert_called_once()


def test_process_context_survives_follow_up(monkeypatch):
    repository, client = Mock(), Mock()
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец", "condition": None}]}
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph, "process_verification": {"status": "PROPERTY_HOLDS"}})
    repository.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(message="Понял.", is_complete=False)
    AnalystWorkflow(repository, client, Mock()).send(uuid4(), "Спасибо")
    assert repository.commit_dialogue.call_args.args[2]["process_graph"] == graph


def test_real_tlc_checks_process_with_branches_and_merge():
    import shutil
    from pathlib import Path

    import pytest
    from agent.process_graph import ProcessGraph
    from agent.process_verification import verify_process

    if not shutil.which("java") or not Path("worker/tla2tools.jar").is_file():
        pytest.skip("Java and TLC are required")
    graph = ProcessGraph.model_validate({
        "states": ["Начало", "Повтор", "Новый", "Конец"],
        "transitions": [
            {"source": "Начало", "target": "Повтор", "condition": "уже загружен"},
            {"source": "Начало", "target": "Новый", "condition": "новый файл"},
            {"source": "Повтор", "target": "Конец"},
            {"source": "Новый", "target": "Конец"},
        ],
    })
    assert verify_process(graph)["status"] == "PROPERTY_HOLDS"


def test_missing_tlc_results_are_not_reported_as_success(monkeypatch):
    from agent.process_graph import ProcessGraph
    from agent.process_verification import verify_process

    monkeypatch.setattr("agent.process_verification.check_model", lambda *a, **k: {
        "validation": {}, "runner": {"outputs": [{"status": "success"}]}, "parsed": []
    })
    graph = ProcessGraph.model_validate({"states": ["Начало"], "transitions": []})
    assert verify_process(graph)["status"] == "INFRASTRUCTURE_ERROR"

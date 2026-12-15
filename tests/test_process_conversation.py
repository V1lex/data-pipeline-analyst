from unittest.mock import Mock
from uuid import uuid4

from agent.analyst.models import AnalystResponse
from agent.workflow import AnalystWorkflow


def test_process_description_waits_for_explicit_approval_before_tlc(monkeypatch):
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
    checker = Mock(return_value={"engine": "TLC", "status": "PROPERTY_HOLDS"})
    monkeypatch.setattr("agent.process_verification.verify_process", checker)
    project_id = uuid4()
    result = AnalystWorkflow(repository, client, Mock()).send(
        project_id, "Построй процесс загрузки файла с проверкой повторной загрузки и валидацией"
    )
    saved = repository.commit_dialogue.call_args.args[2]
    assert saved["process_graph"]["transitions"][1]["condition"] == "уже загружен"
    assert saved.get("process_verification") is None
    assert not saved.get("process_approved")
    checker.assert_not_called()
    assert "Построил схему" in result["response"]["message"]
    repository.commit_dialogue.assert_called_once()


def test_process_approval_runs_tlc_and_records_result(monkeypatch):
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph})
    checker = Mock(return_value={"engine": "TLC", "status": "PROPERTY_HOLDS", "statistics": {"states_generated": 2, "distinct_states": 2, "depth": 2}})
    monkeypatch.setattr("agent.process_verification.verify_process", checker)
    result = AnalystWorkflow(repository, Mock(), Mock()).verify_approved_process(uuid4())
    checker.assert_called_once()
    assert result["status"] == "PROPERTY_HOLDS"
    saved = repository.commit_dialogue.call_args.args[2]
    assert saved["process_approved"] is True
    assert saved["process_verification"]["status"] == "PROPERTY_HOLDS"


def test_process_code_requires_successful_approved_verification():
    import pytest
    from pipeline_generator.errors import PipelineError

    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": {"states": ["Начало"], "transitions": []}})
    generator = Mock()
    with pytest.raises(PipelineError):
        AnalystWorkflow(repository, Mock(), Mock()).generate_process_code(uuid4(), generator)
    generator.generate.assert_not_called()


def test_process_code_is_generated_only_after_approval_and_persisted():
    from pipeline_generator.models import GeneratedCode

    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph, "process_approved": True, "process_verification": {"engine": "TLC", "status": "PROPERTY_HOLDS", "run_id": str(uuid4()), "statistics": {"states_generated": 2, "distinct_states": 2, "depth": 2}}})
    generator = Mock()
    generator.generate.return_value = GeneratedCode(answer="Готово", filename="process.py", content="print(1)", requirements=[], notes=[], provider="test", model="test")
    client = Mock()
    client.generate_response.return_value = AnalystResponse(message="Требования полны", is_complete=True)
    result = AnalystWorkflow(repository, client, Mock()).generate_process_code(uuid4(), generator)
    assert result["filename"] == "process.py"
    assert repository.commit_dialogue.call_args.args[2]["process_code"]["content"] == "print(1)"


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


def test_failed_process_verification_explains_and_suggests_without_generating(monkeypatch):
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository, client = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph})
    client.generate_response.return_value = AnalystResponse(message="Проверьте переход к концу.", is_complete=False)
    monkeypatch.setattr("agent.process_verification.verify_process", lambda graph: {"engine": "TLC", "status": "PROPERTY_UNREACHABLE", "unreachable_state": "Конец"})
    AnalystWorkflow(repository, client, Mock()).verify_approved_process(uuid4())
    call = repository.commit_dialogue.call_args
    assert "Конец" in call.kwargs["assistant"]
    assert "Проверьте переход" in call.kwargs["assistant"]
    assert call.args[2]["process_code"] is None


def test_follow_up_without_a_new_graph_preserves_tlc_but_invalidates_code():
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository, client = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph, "process_approved": True, "process_verification": {"status": "PROPERTY_HOLDS"}, "process_code": {"content": "old"}})
    repository.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(message="Уточните изменение.", is_complete=False)
    AnalystWorkflow(repository, client, Mock()).send(uuid4(), "Измени процесс")
    saved = repository.commit_dialogue.call_args.args[2]
    assert saved["process_graph"] == graph
    assert saved["process_approved"] is True
    assert saved["process_verification"]["status"] == "PROPERTY_HOLDS"
    assert saved["process_code"] is None
    assert "не изменилась" in repository.commit_dialogue.call_args.kwargs["assistant"].lower()


def test_unchanged_graph_keeps_verification_and_says_it_did_not_change():
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец", "condition": None}]}
    verification = {"engine": "TLC", "status": "PROPERTY_HOLDS"}
    repository, client = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph, "process_approved": True, "process_verification": verification})
    repository.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(message="Для примера выберу CSV.", is_complete=False, process_graph=graph)
    result = AnalystWorkflow(repository, client, Mock()).send(uuid4(), "Выбери формат сам")
    saved = repository.commit_dialogue.call_args.args[2]
    assert saved["process_approved"] is True
    assert saved["process_verification"] == verification
    assert "не изменилась" in result["response"]["message"].lower()
    assert "всё верно" not in result["response"]["message"].lower()


def test_generation_clarification_is_saved_as_an_assistant_message():
    from pipeline_generator.errors import PipelineError
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository, generator = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"history": [], "process_graph": graph, "process_approved": True, "process_verification": {"engine": "TLC", "status": "PROPERTY_HOLDS", "run_id": str(uuid4()), "statistics": {"states_generated": 2, "distinct_states": 2, "depth": 2}}})
    generator.generate.side_effect = PipelineError("NEEDS_CLARIFICATION", "Требования нужно уточнить.", details={"answer": "Нужно уточнить хранилище.", "questions": ["Где хранить данные?"]})
    client = Mock()
    client.generate_response.return_value = AnalystResponse(message="Требования полны", is_complete=True)
    result = AnalystWorkflow(repository, client, Mock()).generate_process_code(uuid4(), generator)
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert "Где хранить данные?" in repository.commit_dialogue.call_args.kwargs["assistant"]
    assert repository.commit_dialogue.call_args.args[2]["history"][-1]["role"] == "model"


def test_code_readiness_questions_block_generation_after_tlc():
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository, client, generator = Mock(), Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"history": [], "process_graph": graph, "process_approved": True, "process_verification": {"engine": "TLC", "status": "PROPERTY_HOLDS", "run_id": str(uuid4()), "statistics": {"states_generated": 2, "distinct_states": 2, "depth": 2}}})
    from agent.analyst.models import ClarificationQuestion, QuestionCategory
    client.generate_response.return_value = AnalystResponse(message="Перед кодом уточним формат.", is_complete=False, clarification_questions=[ClarificationQuestion(category=QuestionCategory.SOURCES, question="Какой формат файла?")])
    result = AnalystWorkflow(repository, client, Mock()).generate_process_code(uuid4(), generator)
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert "Какой формат файла?" in result["message"]
    generator.generate.assert_not_called()


def test_process_graph_with_unanswered_questions_cannot_be_approved():
    import pytest
    from pipeline_generator.errors import PipelineError
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {"process_graph": graph, "last_response": {"clarification_questions": [{"question": "Какие условия?"}]}})
    with pytest.raises(PipelineError, match="REQUIREMENTS_INCOMPLETE"):
        AnalystWorkflow(repository, Mock(), Mock()).verify_approved_process(uuid4())


def test_questions_block_publishing_new_process_graph():
    from agent.analyst.models import ClarificationQuestion, QuestionCategory
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    repository, client = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    repository.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(message="Уточним процесс.", is_complete=False, process_graph=graph, clarification_questions=[ClarificationQuestion(category=QuestionCategory.GENERAL, question="Что происходит при ошибке?")])
    result = AnalystWorkflow(repository, client, Mock()).send(uuid4(), "Нужен процесс")
    assert result["response"]["process_graph"] is None
    assert repository.commit_dialogue.call_args.args[2].get("process_graph") is None
    assert "Всё верно?" not in result["response"]["message"]

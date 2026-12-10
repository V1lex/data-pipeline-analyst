import json
import os
import shutil
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from agent.analyst.session import AnalystSession
from agent.process_graph import ProcessGraph
from agent.process_verification import build_process_model, verify_process
from agent.workflow import AnalystWorkflow, pipeline_messages
from compiler.formal_check.src.models.models import RunnerOutput, Status
from compiler.formal_check.src.services import checker
from compiler.formal_check.tests.test_checker import SUCCESS, message
from pipeline_generator.errors import PipelineError


@pytest.fixture
def process_chat():
    client = Mock()
    repository = Mock()
    session = AnalystSession(llm_client=client)
    session.set_draft({"sources": [{"id": "orders"}], "steps": [], "sinks": []})
    snapshot = session.snapshot()
    repository.begin_dialogue.return_value = (uuid4(), snapshot)
    return AnalystWorkflow(repository, client, Mock())


@pytest.mark.parametrize(
    ("edges", "expected"),
    [
        ([("a", "b"), ("a", "c")], None),
        ([("a", "b"), ("b", "a")], "цикл"),
        ([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")], "слияние"),
    ],
)
def test_process_turn_checks_model_graph_and_preserves_pipeline_snapshot(process_chat, edges, expected):
    states = sorted({state for edge in edges for state in edge})
    process_chat.client.generate_json.return_value = json.dumps(
        {
            "states": states,
            "transitions": [{"source": start, "target": end} for start, end in edges],
        }
    )
    project_id = uuid4()
    command = "/процесс Проверь схему загрузки файла"
    turn = process_chat.send(project_id, command)

    assert turn["mode"] == "process"
    assert turn["response"]["valid"] == (expected is None)
    if expected is None:
        assert "a → b" in turn["response"]["message"]
        assert turn["response"]["graph"]["states"] == states
    else:
        assert expected in turn["response"]["message"]
    process_chat.repository.selected_source_files.assert_not_called()
    process_chat.client.generate_response.assert_not_called()
    assert process_chat.client.generate_json.call_args.args[1] == "Проверь схему загрузки файла"
    lease, snapshot = process_chat.repository.begin_dialogue.return_value
    process_chat.repository.commit_dialogue.assert_called_once_with(
        project_id,
        lease,
        snapshot,
        user=command,
        assistant=turn["response"]["message"],
        attachments=[],
        process_graph=turn["response"].get("graph"),
    )
    process_chat.repository.abort_dialogue.assert_called_once_with(project_id, lease)


def test_process_turn_with_invalid_model_format_reports_provider_error(process_chat):
    process_chat.client.generate_json.return_value = "Неверный JSON"
    with pytest.raises(PipelineError) as error:
        process_chat.send(uuid4(), "/процесс Проверь схему загрузки файла")
    assert error.value.code == "LLM_INVALID_RESPONSE"
    process_chat.repository.commit_dialogue.assert_not_called()
    process_chat.repository.abort_dialogue.assert_called_once()


def test_process_turn_excludes_its_messages_from_pipeline_version():
    dialogue = [
        {"role": "user", "content": "Отфильтруй заказы"},
        {"role": "assistant", "content": "Уточните условие"},
        {"role": "user", "content": "/процесс Проверяем загрузку"},
        {"role": "assistant", "content": "Схема процесса прошла проверку"},
        {"role": "user", "content": "Сумма больше 100"},
    ]
    assert list(pipeline_messages(dialogue)) == dialogue[:2] + dialogue[4:]


def test_process_turn_through_chat_api(process_chat):
    from api.app import create_app
    from fastapi.testclient import TestClient

    process_chat.client.generate_json.return_value = json.dumps(
        {
            "states": ["Получен файл", "Файл проверен"],
            "transitions": [{"source": "Получен файл", "target": "Файл проверен"}],
        }
    )
    app = create_app(
        repository=process_chat.repository,
        analyst_client=process_chat.client,
        builder=process_chat.builder,
    )
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/projects/{uuid4()}/messages",
            json={"content": "/процесс Получили файл и проверили его"},
        )
    assert response.status_code == 200
    assert response.json()["mode"] == "process"
    assert response.json()["response"]["valid"] is True


def test_teacher_process_compiles_to_tlc_checks_for_all_three_outcomes(monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples/file-ingestion/process-graph.json"
    graph = ProcessGraph.model_validate_json(example.read_text(encoding="utf-8"))
    model = build_process_model(graph)
    assert model["initial"] == {"stage": "S1"}
    assert {prop["id"] for prop in model["properties"]} == {
        "NoEarlyDeadlock", "ReachS3", "ReachS6", "ReachS7",
    }

    def run(*, config_path, **kwargs):
        if config_path.name in {"safety.cfg", "ReachS7.cfg"}:
            stdout = SUCCESS
        else:
            stage = config_path.stem.removeprefix("Reach")
            stdout = message(f"Invariant {config_path.stem} is violated.", "2110:1") + message(
                f'1: <Initial predicate>\nstage = "{stage}"', "2217:4"
            )
        return RunnerOutput(stdout=stdout, stderr="", exit_code=0, status=Status.SUCCESS)

    monkeypatch.setattr(checker, "run_tlc", run)
    assert verify_process(graph) == {
        "status": "PROPERTY_UNREACHABLE",
        "engine": "TLC",
        "unreachable_state": "Ошибка валидации",
    }


def test_real_tlc_checks_teacher_process():
    root = Path(__file__).resolve().parents[1]
    if not shutil.which(os.getenv("JAVA_BIN", "java")) or not Path(
        os.getenv("TLC_JAR_PATH", str(root / "worker/tla2tools.jar"))
    ).is_file():
        pytest.skip("Java and the TLC jar are required")
    example = root / "examples/file-ingestion/process-graph.json"
    graph = ProcessGraph.model_validate_json(example.read_text(encoding="utf-8"))
    assert verify_process(graph) == {"status": "PROPERTY_HOLDS", "engine": "TLC"}

from uuid import uuid4

import pytest
from agent.analyst.models import AnalystResponse
from agent.process_graph import ProcessGraph
from agent.process_verification import build_process_model
from fastapi.testclient import TestClient
from pipeline_generator.models import Completion


class Model:
    def __init__(self, specification):
        self.spec = specification

    def generate_response(self, **kwargs):
        return AnalystResponse(
            message="Требования собраны. Проверьте спецификацию.",
            is_complete=True,
            draft=self.spec.model_dump(mode="json", by_alias=True),
        )


class CodeModel:
    def complete(self, *args, **kwargs):
        if args[2].get("title") == "CodeReview":
            return Completion(text='{"status":"PASS","issues":[]}', finish_reason="STOP", provider="test", model="injected")
        return Completion(
            text='{"status":"GENERATED","answer":"Готово","filename":"pipeline.py","content":"print(1)\\n","requirements":[],"notes":[],"questions":[]}',
            finish_reason="STOP",
            provider="test",
            model="injected",
        )


def test_analyst_code_is_not_published_as_a_verified_artifact(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    class PrematureCodeModel:
        def generate_response(self, **kwargs):
            return AnalystResponse(message="Черновик готов.\n```python\nprint(1)\n```", is_complete=False)

    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=PrematureCodeModel(), builder=MockSpecificationBuilder(), generation_client=CodeModel())) as client:
        project_id = client.post("/api/v1/projects", json={"name": "review gate"}).json()["id"]
        response = client.post(f"/api/v1/projects/{project_id}/messages", json={"content": "Нужен PySpark"})
        assert response.status_code == 200
        assert "print(1)" not in response.json()["response"]["message"]
        project = client.get(f"/api/v1/projects/{project_id}").json()
        assert "print(1)" not in project["messages"][-1]["content"]


def test_complete_draft_without_questions_can_build_despite_model_flag(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    builder = MockSpecificationBuilder()
    spec = builder.build_verifiable_specification([])

    class ModelWithPessimisticFlag:
        def generate_response(self, **kwargs):
            return AnalystResponse(message="Черновик готов", is_complete=False, draft=spec.model_dump(mode="json", by_alias=True))

    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=ModelWithPessimisticFlag(), builder=builder, generation_client=CodeModel())) as client:
        project_id = client.post("/api/v1/projects", json={"name": "complete draft"}).json()["id"]
        message = client.post(f"/api/v1/projects/{project_id}/messages", json={"content": "Подготовь PySpark"})
        assert message.json()["state"] == "draft_complete"
        built = client.post(f"/api/v1/projects/{project_id}/specifications/build")
        assert built.status_code == 201, built.text


@pytest.fixture
def app_client(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    builder = MockSpecificationBuilder()
    spec = builder.build_verifiable_specification([])
    app = create_app(auth_required=False,
        repository=repository,
        analyst_client=Model(spec),
        builder=builder,
        generation_client=CodeModel(),
    )
    with TestClient(app) as client:
        yield client


def test_complete_http_flow_uses_real_postgres_and_worker(app_client, repository):
    from worker.src.runner import process_one

    client = app_client
    project = client.post("/api/v1/projects", json={"name": "MVP"}).json()
    pid = project["id"]
    assert client.get("/api/v1/projects").json()[0]["id"] == pid
    message = client.post(
        f"/api/v1/projects/{pid}/messages", json={"content": "Заказы из parquet в витрину"}
    )
    assert message.status_code == 200, message.text
    assert message.json()["state"] == "draft_complete"
    built = client.post(f"/api/v1/projects/{pid}/specifications/build")
    assert built.status_code == 201, built.text
    sid = built.json()["id"]
    assert client.post(f"/api/v1/specifications/{sid}/verify").status_code == 409
    assert (
        client.post(
            f"/api/v1/specifications/{sid}/generate", json={"request_id": str(uuid4())}
        ).status_code
        == 409
    )
    assert client.post(f"/api/v1/specifications/{sid}/approve").status_code == 200
    verified = client.post(f"/api/v1/specifications/{sid}/verify")
    assert verified.status_code == 202
    assert process_one(repository)
    history = client.get(f"/api/v1/specifications/{sid}").json()
    assert history["verifications"][-1]["result_json"]["status"] == "PROPERTY_HOLDS"
    request = {"request_id": str(uuid4())}
    generated = client.post(f"/api/v1/specifications/{sid}/generate", json=request)
    assert generated.status_code == 200, generated.text
    code = generated.json()
    assert code["content"] == "print(1)\n"
    assert code["code_validation"] == "llm_reviewed"
    assert client.post(f"/api/v1/specifications/{sid}/generate", json=request).json() == code
    assert client.get(f"/api/v1/specifications/{sid}").json()["artifacts"][0]["answer"] == "Готово"
    assert client.get(f"/api/v1/specifications/{sid}").json()["artifacts"][0]["code_validation"] == "llm_reviewed"
    download = client.get(f"/api/v1/specifications/{sid}/artifacts/{code['artifact_id']}")
    assert download.text == code["content"]
    assert "attachment" in download.headers["content-disposition"]
    assert len(client.get(f"/api/v1/projects/{pid}").json()["messages"]) == 2


def test_manual_model_cannot_supply_a_verification_verdict(app_client):
    response = app_client.post("/api/v1/verifications/result", json={"status": "PROPERTY_HOLDS"})
    assert response.status_code == 404


def test_health_without_gemini_configuration(repository):
    from api.app import create_app

    client = TestClient(create_app(auth_required=False, repository=repository))
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_invalid_json_specification_and_missing_ids_are_controlled(app_client):
    assert app_client.get(f"/api/v1/specifications/{uuid4()}").status_code == 404
    assert app_client.post("/api/v1/projects", json={"name": "   "}).status_code == 422
    assert app_client.post("/api/v1/projects/no/messages", json={"content": ""}).status_code == 422


def test_cached_generation_survives_missing_provider_after_restart(
    app_client, repository, monkeypatch
):
    from api.app import create_app

    from worker.src.runner import process_one

    pid = app_client.post("/api/v1/projects", json={"name": "Durable code"}).json()["id"]
    app_client.post(f"/api/v1/projects/{pid}/messages", json={"content": "orders to mart"})
    sid = app_client.post(f"/api/v1/projects/{pid}/specifications/build").json()["id"]
    app_client.post(f"/api/v1/specifications/{sid}/approve")
    app_client.post(f"/api/v1/specifications/{sid}/verify")
    assert process_one(repository)
    body = {"request_id": str(uuid4())}
    saved = app_client.post(f"/api/v1/specifications/{sid}/generate", json=body)
    assert saved.status_code == 200
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with TestClient(create_app(auth_required=False, repository=repository)) as restarted:
        replay = restarted.post(f"/api/v1/specifications/{sid}/generate", json=body)
        assert replay.status_code == 200, replay.text
        assert replay.json() == saved.json()


def test_stale_build_cannot_attach_to_newer_conversation(app_client, repository, monkeypatch):
    import agent.pipeline_formal_model as module

    pid = app_client.post("/api/v1/projects", json={"name": "Lease race"}).json()["id"]
    app_client.post(f"/api/v1/projects/{pid}/messages", json={"content": "old requirements"})
    original = module.formalize_pipeline

    def expired(specification):
        result = original(specification)
        with repository.connect() as con:
            con.execute(
                "UPDATE projects SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                (pid,),
            )
        lease, snapshot = repository.begin_dialogue(pid)
        repository.commit_dialogue(
            pid, lease, snapshot, user="new requirements", assistant="new response"
        )
        return result

    monkeypatch.setattr(module, "formalize_pipeline", expired)
    response = app_client.post(f"/api/v1/projects/{pid}/specifications/build")
    assert response.status_code == 409, response.text
    assert repository.list_specifications(pid) == []


def test_formal_model_build_does_not_call_builder_or_change_source(app_client, monkeypatch):
    from agent.analyst.specification_builder import MockSpecificationBuilder

    pid = app_client.post("/api/v1/projects", json={"name": "Preserve values"}).json()["id"]
    app_client.post(f"/api/v1/projects/{pid}/messages", json={"content": "explicit input"})
    def changed(self, history):
        raise AssertionError("Formalization must not invoke the LLM builder")

    monkeypatch.setattr(MockSpecificationBuilder, "build_verifiable_specification", changed)
    response = app_client.post(f"/api/v1/projects/{pid}/specifications/build")
    assert response.status_code == 201, response.text
    assert response.json()["context_json"]["pipeline_specification"]["sources"][0]["location"] == "s3://lake/orders/"


def test_concurrent_first_requests_share_one_provider(repository, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor

    import agent.analyst.polza as module
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    builder = MockSpecificationBuilder()
    spec = builder.build_verifiable_specification([])
    created, closed = [], []

    class SDK:
        def close(self):
            closed.append(self)

    class Provider(Model):
        def __init__(self, **kwargs):
            created.append(self)
            time.sleep(0.05)
            super().__init__(spec)
            self.client = SDK()

        def close(self):
            self.client.close()

    monkeypatch.setattr(module, "PolzaLLMClient", Provider)
    app = create_app(auth_required=False, repository=repository, builder=builder, generation_client=CodeModel())
    with TestClient(app) as client:
        projects = [
            client.post("/api/v1/projects", json={"name": str(i)}).json()["id"] for i in range(2)
        ]
        with ThreadPoolExecutor(2) as pool:
            replies = list(
                pool.map(
                    lambda pid: client.post(
                        f"/api/v1/projects/{pid}/messages", json={"content": "orders"}
                    ),
                    projects,
                )
            )
        assert all(reply.status_code == 200 for reply in replies)
        assert len(created) == 1
    assert len(closed) == 1


def test_rename_project_persists_without_changing_history(app_client):
    client = app_client
    pid = client.post("/api/v1/projects", json={"name": "Old"}).json()["id"]
    client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Orders"})
    client.post(f"/api/v1/projects/{pid}/specifications/build")
    before = client.get(f"/api/v1/projects/{pid}").json()
    response = client.patch(f"/api/v1/projects/{pid}", json={"name": "  Новое название  "})
    assert response.status_code == 200, response.text
    after = client.get(f"/api/v1/projects/{pid}").json()
    assert after["name"] == "Новое название"
    assert after["messages"] == before["messages"]
    assert after["analyst"] == before["analyst"]
    assert after["specifications"] == before["specifications"]
    assert client.get("/api/v1/projects").json()[0]["name"] == "Новое название"


def test_project_management_validates_names_and_missing_ids(app_client):
    pid = app_client.post("/api/v1/projects", json={"name": "Original"}).json()["id"]
    for name in ["   ", "a" * 201]:
        assert app_client.patch(f"/api/v1/projects/{pid}", json={"name": name}).status_code == 422
    missing = uuid4()
    assert (
        app_client.patch(f"/api/v1/projects/{missing}", json={"name": "Valid"}).status_code == 404
    )
    assert app_client.delete(f"/api/v1/projects/{missing}").status_code == 404
    assert app_client.get(f"/api/v1/projects/{pid}").json()["name"] == "Original"


def test_delete_project_cascades_saved_history_and_leaves_other_chats(app_client, repository):
    from worker.src.runner import process_one

    client = app_client
    pid = client.post("/api/v1/projects", json={"name": "Delete this"}).json()["id"]
    other = client.post("/api/v1/projects", json={"name": "Keep this"}).json()["id"]
    client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Orders"})
    sid = client.post(f"/api/v1/projects/{pid}/specifications/build").json()["id"]
    client.post(f"/api/v1/specifications/{sid}/approve")
    client.post(f"/api/v1/specifications/{sid}/verify")
    assert process_one(repository)
    saved = client.post(f"/api/v1/specifications/{sid}/generate", json={"request_id": str(uuid4())})
    assert saved.status_code == 200, saved.text
    run = client.get(f"/api/v1/specifications/{sid}").json()["verifications"][0]
    with repository.connect() as connection:
        connection.execute(
            "INSERT INTO property_results(id,run_id,property_id,status) VALUES (%s,%s,%s,%s)",
            (uuid4(), run["id"], "cascade_test", "PROPERTY_HOLDS"),
        )
    deleted = client.delete(f"/api/v1/projects/{pid}")
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/api/v1/projects/{pid}").status_code == 404
    assert client.get(f"/api/v1/specifications/{sid}").status_code == 404
    assert (
        client.get(
            f"/api/v1/specifications/{sid}/artifacts/{saved.json()['artifact_id']}"
        ).status_code
        == 404
    )
    assert [p["id"] for p in client.get("/api/v1/projects").json()] == [other]
    with repository.connect() as connection:
        for table in [
            "messages",
            "specifications",
            "verification_runs",
            "property_results",
            "artifacts",
        ]:
            assert connection.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


def test_deleting_project_during_worker_check_discards_result(app_client, repository):
    from worker.src.runner import process_one

    client = app_client
    pid = client.post("/api/v1/projects", json={"name": "In flight"}).json()["id"]
    client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Orders"})
    sid = client.post(f"/api/v1/projects/{pid}/specifications/build").json()["id"]
    client.post(f"/api/v1/specifications/{sid}/approve")
    client.post(f"/api/v1/specifications/{sid}/verify")

    def checker(data):
        assert client.delete(f"/api/v1/projects/{pid}").status_code == 200
        return {"status": "PROPERTY_HOLDS", "engine": "TLC", "statistics": {}}

    assert process_one(repository, checker=checker)
    assert client.get(f"/api/v1/projects/{pid}").status_code == 404
    assert repository.claim_verification() is None


def test_verification_explanation_belongs_to_selected_version(app_client, repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder

    project = repository.create_project("Explain")
    specification = MockSpecificationBuilder().build_verifiable_specification([])
    spec_id = repository.create_specification(project, specification, "Requirements", [], {})
    run_id = repository.enqueue_verification(spec_id)
    attempt = repository.claim_verification()
    repository.finish_verification(
        run_id, {"status": "PROPERTY_UNREACHABLE", "property_id": "P"}, attempt["lease_token"]
    )
    response = app_client.get(
        f"/api/v1/specifications/{spec_id}/verifications/{run_id}/explanation"
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PROPERTY_UNREACHABLE"
    other = repository.create_specification(project, specification, "Other", [], {})
    assert (
        app_client.get(
            f"/api/v1/specifications/{other}/verifications/{run_id}/explanation"
        ).status_code
        == 404
    )


def test_upload_and_preview_source_files_are_project_scoped(app_client, repository):
    first = repository.create_project("Sources")
    other = repository.create_project("Other")
    response = app_client.post(
        f"/api/v1/projects/{first}/sources",
        files={"file": ("orders.csv", "city;amount\nМосква;42\n".encode(), "text/csv")},
    )
    assert response.status_code == 201, response.text
    source = response.json()
    assert source["profile"]["sample"][0]["city"] == "Москва"
    assert len(app_client.get(f"/api/v1/projects/{first}/sources").json()) == 1
    assert app_client.get(f"/api/v1/projects/{other}/sources/{source['id']}").status_code == 404


def test_retried_source_upload_does_not_create_duplicate(app_client):
    project = app_client.post("/api/v1/projects", json={"name": "Retry"}).json()["id"]
    request_id = str(uuid4())

    def upload(content):
        return app_client.post(
            f"/api/v1/projects/{project}/sources",
            data={"request_id": request_id},
            files={"file": ("data.csv", content, "text/csv")},
        )

    first = upload(b"a,b\n1,2\n")
    second = upload(b"a,b\n1,2\n")
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert len(app_client.get(f"/api/v1/projects/{project}/sources").json()) == 1
    assert upload(b"a,b\n3,4\n").status_code == 422


def test_upload_invalid_content_returns_safe_error(app_client, repository):
    project = repository.create_project("Sources")
    response = app_client.post(
        f"/api/v1/projects/{project}/sources",
        files={"file": ("nested.json", b'[{"a": {"b": 1}}]', "application/json")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FILE_INVALID"
    assert repository.list_source_files(project) == []


def test_select_source_files_via_api(app_client, repository):
    project = repository.create_project("Selected")
    source = repository.store_source_file(
        project, "a.csv", b"a,b\n1,2\n", {"format": "csv"}, max_files=3
    )
    response = app_client.put(
        f"/api/v1/projects/{project}/sources/selection", json={"file_ids": [str(source)]}
    )
    assert response.status_code == 200, response.text
    assert response.json()[0]["id"] == str(source)
    assert app_client.get(f"/api/v1/projects/{project}/sources/selection").json()[0]["id"] == str(
        source
    )


def test_message_preserves_attached_files_in_history(app_client, repository):
    project = repository.create_project("Attachments")
    first = repository.store_source_file(
        project, "orders.csv", b"a\n1\n", {"columns": []}, max_files=20
    )
    second = repository.store_source_file(
        project, "prices.csv", b"a\n2\n", {"columns": []}, max_files=20
    )
    repository.select_source_files(project, [first, second])
    response = app_client.post(
        f"/api/v1/projects/{project}/messages",
        json={"content": "Обработай", "file_ids": [str(second)]},
    )
    assert response.status_code == 200, response.text
    messages = app_client.get(f"/api/v1/projects/{project}").json()["messages"]
    user = next(message for message in messages if message["role"] == "user")
    assert user["attachments"] == [{"id": str(second), "filename": "prices.csv"}]


def test_execution_api_requires_verified_saved_artifact_and_queues_idempotently(
    app_client, repository
):
    from test_execution_storage import prepared

    _, spec, source, artifact = prepared(repository)
    request_id = uuid4()
    payload = {
        "artifact_id": str(artifact),
        "request_id": str(request_id),
        "inputs": {"--orders": str(source)},
    }
    response = app_client.post(f"/api/v1/specifications/{spec}/executions", json=payload)
    assert response.status_code == 202, response.text
    assert response.json()["id"] == str(request_id)
    assert (
        app_client.post(f"/api/v1/specifications/{spec}/executions", json=payload).status_code
        == 202
    )
    history = app_client.get(f"/api/v1/specifications/{spec}/executions")
    assert len(history.json()) == 1 and history.json()[0]["status"] == "QUEUED"


def test_execution_result_and_csv_download_only_when_ready(app_client, repository):
    from execution.storage import ExecutionStore
    from test_execution_storage import prepared

    _, spec, source, artifact = prepared(repository)
    store = ExecutionStore(repository)
    run = store.enqueue(spec, artifact, {"--orders": source}, uuid4())
    assert (
        app_client.get(f"/api/v1/specifications/{spec}/executions/{run}/result").status_code == 409
    )
    attempt = store.claim()
    store.finish(
        run,
        attempt["lease_token"],
        "SUCCEEDED",
        archive=b"zip-data",
        csv_data=b"a,b\n1,2\n",
        preview={"rows": []},
    )
    assert (
        app_client.get(f"/api/v1/specifications/{spec}/executions/{run}/result").content
        == b"zip-data"
    )
    csv = app_client.get(f"/api/v1/specifications/{spec}/executions/{run}/result.csv")
    assert csv.status_code == 200 and csv.content == b"a,b\n1,2\n"


def test_process_flow_requires_agreement_and_returns_reviewed_file(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}

    class ProcessModel:
        def generate_response(self, **kwargs):
            if "отдельный этап после TLC" in kwargs.get("system_instruction", ""):
                return AnalystResponse(message="Требования полны.", is_complete=True)
            return AnalystResponse(message="После начала процесс завершается.", is_complete=False, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)))

    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=ProcessModel(), builder=MockSpecificationBuilder(), generation_client=CodeModel())) as client:
        pid = client.post("/api/v1/projects", json={"name": "process"}).json()["id"]
        assert client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Построй процесс"}).status_code == 200
        assert client.post(f"/api/v1/projects/{pid}/process/code").status_code == 409
        result = client.post(f"/api/v1/projects/{pid}/process/verify")
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "PROPERTY_HOLDS"
        code = client.post(f"/api/v1/projects/{pid}/process/code")
        assert code.status_code == 200, code.text
        assert code.json()["code_validation"] == "llm_reviewed"
        assert client.get(f"/api/v1/projects/{pid}").json()["analyst"]["process_code"]["content"] == "print(1)\n"


def test_process_clarification_is_a_persisted_conversation_turn(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    class ProcessModel:
        def generate_response(self, **kwargs):
            if "отдельный этап после TLC" in kwargs.get("system_instruction", ""):
                return AnalystResponse(message="Требования полны.", is_complete=True)
            return AnalystResponse(message="План готов.", is_complete=False, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)))
    class QuestionsModel:
        def complete(self, *args, **kwargs):
            return Completion(text='{"status":"NEEDS_CLARIFICATION","answer":"Уточните данные.","filename":"","content":"","requirements":[],"notes":[],"questions":["Какое хранилище?"]}', finish_reason="STOP", provider="test", model="test")
    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=ProcessModel(), builder=MockSpecificationBuilder(), generation_client=QuestionsModel())) as client:
        pid = client.post("/api/v1/projects", json={"name": "clarification"}).json()["id"]
        assert client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Построй процесс"}).status_code == 200
        assert client.post(f"/api/v1/projects/{pid}/process/verify").json()["status"] == "PROPERTY_HOLDS"
        result = client.post(f"/api/v1/projects/{pid}/process/code")
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "NEEDS_CLARIFICATION"
        assert "Какое хранилище?" in client.get(f"/api/v1/projects/{pid}").json()["messages"][-1]["content"]
        followup = client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Это тест, выбери сам"})
        assert followup.status_code == 200, followup.text
        project = client.get(f"/api/v1/projects/{pid}").json()
        assert project["analyst"]["process_approved"] is True
        assert project["analyst"]["process_verification"]["status"] == "PROPERTY_HOLDS"


def test_questions_before_graph_and_after_tlc_block_code_until_answered(repository):
    import json

    from agent.analyst.models import ClarificationQuestion, QuestionCategory
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app

    graph = {"states": ["Проверка", "Успех", "Ошибка"], "transitions": [{"source": "Проверка", "target": "Успех", "condition": "валиден"}, {"source": "Проверка", "target": "Ошибка", "condition": "невалиден"}]}
    class ClarifyingModel:
        def generate_response(self, **kwargs):
            system = kwargs.get("system_instruction", "")
            messages = kwargs["messages"]
            if "отдельный этап после TLC" in system:
                dialogue = json.loads(messages[0].content)["dialogue"]
                if not any("CSV" in m["content"] for m in dialogue if m["role"] == "user"):
                    return AnalystResponse(message="Перед кодом уточним формат.", is_complete=False, clarification_questions=[ClarificationQuestion(category=QuestionCategory.SOURCES, question="Какой формат файла?")])
                return AnalystResponse(message="Детали согласованы.", is_complete=True)
            if messages[-1].content == "Обработай файл":
                return AnalystResponse(message="Уточним процесс.", is_complete=False, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)), clarification_questions=[ClarificationQuestion(category=QuestionCategory.BUSINESS_RULES, question="Что делать при ошибке?")])
            return AnalystResponse(message="План готов.", is_complete=True, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)))
    code_model = CodeModel()
    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=ClarifyingModel(), builder=MockSpecificationBuilder(), generation_client=code_model)) as client:
        pid = client.post("/api/v1/projects", json={"name": "two stages"}).json()["id"]
        first = client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Обработай файл"}).json()
        assert first["response"]["process_graph"] is None
        assert client.post(f"/api/v1/projects/{pid}/process/verify").status_code == 409
        assert client.post(f"/api/v1/projects/{pid}/messages", json={"content": "При ошибке заверши обработку"}).status_code == 200
        assert client.post(f"/api/v1/projects/{pid}/process/verify").json()["status"] == "PROPERTY_HOLDS"
        question = client.post(f"/api/v1/projects/{pid}/process/code").json()
        assert question["status"] == "NEEDS_CLARIFICATION"
        assert "формат" in question["message"]
        assert client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Читай CSV"}).status_code == 200
        code = client.post(f"/api/v1/projects/{pid}/process/code")
        assert code.status_code == 200, code.text
        assert code.json()["code_validation"] == "llm_reviewed"


def test_delegated_example_moves_past_repeated_questions(repository):
    from agent.analyst.specification_builder import MockSpecificationBuilder
    from api.app import create_app
    graph = {"states": ["Проверка", "Конец"], "transitions": [{"source": "Проверка", "target": "Конец"}]}
    old_question = "Какой формат и хранилище использовать?"
    class DelegatingModel:
        calls = 0
        def generate_response(self, **kwargs):
            system, messages = kwargs.get("system_instruction", ""), kwargs["messages"]
            if "отдельный этап после TLC" in system:
                return AnalystResponse(message="Все требования учтены.", is_complete=True)
            if messages[-1].content.startswith("выбери"):
                self.calls += 1
                if self.calls == 1:
                    return AnalystResponse(message=old_question, is_complete=False)
                return AnalystResponse(message="Возьму локальный CSV; правило amount > 100.", is_complete=True, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)))
            return AnalystResponse(message="План готов.", is_complete=True, process_graph=graph, formal_model=build_process_model(ProcessGraph.model_validate(graph)))
    model = DelegatingModel()
    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=model, builder=MockSpecificationBuilder(), generation_client=CodeModel())) as client:
        pid = client.post("/api/v1/projects", json={"name": "delegated example"}).json()["id"]
        assert client.post(f"/api/v1/projects/{pid}/messages", json={"content": "Построй процесс"}).status_code == 200
        assert client.post(f"/api/v1/projects/{pid}/process/verify").json()["status"] == "PROPERTY_HOLDS"
        lease, snapshot = repository.begin_dialogue(pid)
        snapshot["history"].append({"role": "model", "content": old_question})
        repository.commit_dialogue(pid, lease, snapshot, assistant=old_question)
        result = client.post(f"/api/v1/projects/{pid}/messages", json={"content": "выбери всё сам для теста, только amount > 100"})
        assert result.status_code == 200, result.text
        assert "amount > 100" in result.json()["response"]["message"]
        assert model.calls == 2
        code = client.post(f"/api/v1/projects/{pid}/process/code")
        assert code.status_code == 200, code.text
        assert code.json()["code_validation"] == "llm_reviewed"

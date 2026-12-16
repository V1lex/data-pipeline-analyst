from unittest.mock import Mock
from uuid import uuid4

from agent.analyst.models import AnalystResponse
from api.app import create_app
from fastapi.testclient import TestClient


def test_text_attachment_reaches_analyst_and_is_saved_in_same_dialogue():
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    repository.selected_source_files.return_value = []
    analyst = Mock()
    analyst.generate_response.return_value = AnalystResponse(message="Понял документ", is_complete=False)
    client = TestClient(create_app(auth_required=False, repository=repository, analyst_client=analyst, builder=Mock()))
    response = client.post(
        f"/api/v1/projects/{uuid4()}/documents",
        data={"content": "Прочитай файл"},
        files=[("file", ("схема.md", "Файл → проверка → готово".encode(), "text/markdown"))],
    )
    assert response.status_code == 200
    messages = analyst.generate_response.call_args.kwargs["messages"]
    assert any("Файл → проверка → готово" in message.content for message in messages)
    assert repository.commit_dialogue.call_args.kwargs["user"] == "Прочитай файл"
    assert repository.commit_dialogue.call_args.kwargs["attachments"][0]["filename"] == "схема.md"


def test_image_attachment_is_sent_to_vision_model():
    from agent.chat_documents import ChatDocument, extract_documents

    document = ChatDocument.from_upload("diagram.png", bytes.fromhex("89504e470d0a1a0a") + b"data")
    client = Mock()
    client.generate_json.return_value = '{"content":"Начало → конец"}'
    assert "Начало → конец" in extract_documents([document], client)
    parts = client.generate_json.call_args.args[1]
    assert parts[1]["type"] == "image_url"


def test_pdf_attachment_reaches_vision_then_analyst():
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    repository.selected_source_files.return_value = []
    analyst = Mock()
    analyst.generate_json.return_value = '{"content":"Проверка документа"}'
    analyst.generate_response.return_value = AnalystResponse(message="Прочитал", is_complete=False)
    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=analyst, builder=Mock())) as client:
        response = client.post(
            f"/api/v1/projects/{uuid4()}/documents",
            data={"content": "Что в файле?"},
            files={"file": ("scheme.pdf", b"%PDF-1.7 data", "application/pdf")},
        )
    assert response.status_code == 200
    assert analyst.generate_json.call_args.args[1][1]["type"] == "file"
    messages = analyst.generate_response.call_args.kwargs["messages"]
    assert any("Проверка документа" in message.content for message in messages)


def test_process_pdf_produces_graph_in_same_chat(monkeypatch):
    from agent.process_graph import ProcessGraph
    from agent.process_verification import build_process_model

    repository, analyst = Mock(), Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    repository.selected_source_files.return_value = []
    analyst.generate_json.return_value = '{"content":"Файл: если новый — загрузить, иначе завершить."}'
    analyst.generate_response.return_value = AnalystResponse(
        message="Построил схему.", is_complete=False,
        process_graph={"states": ["Проверка", "Загрузка", "Конец"], "transitions": [
            {"source": "Проверка", "target": "Загрузка", "condition": "новый"},
            {"source": "Проверка", "target": "Конец", "condition": "уже загружен"},
            {"source": "Загрузка", "target": "Конец"},
        ]},
    )
    graph = analyst.generate_response.return_value.process_graph
    analyst.generate_response.return_value.formal_model = build_process_model(ProcessGraph.model_validate(graph))
    checker = Mock(return_value={"status": "PROPERTY_HOLDS", "engine": "TLC"})
    monkeypatch.setattr("agent.process_verification.verify_formal_model", checker)
    project_id = uuid4()
    with TestClient(create_app(auth_required=False, repository=repository, analyst_client=analyst, builder=Mock())) as client:
        response = client.post(
            f"/api/v1/projects/{project_id}/documents",
            data={"content": "Проанализируй файл"},
            files={"file": ("scheme.pdf", b"%PDF-1.7 data", "application/pdf")},
        )
    assert response.status_code == 200
    assert response.json()["response"]["process_graph"]["states"][0] == "Проверка"
    assert repository.commit_dialogue.call_args.args[0] == project_id
    assert repository.commit_dialogue.call_args.args[2]["process_verification"] is None
    checker.assert_not_called()


def test_invalid_document_is_rejected():
    import pytest
    from agent.chat_documents import ChatDocument
    from pipeline_generator.errors import PipelineError

    with pytest.raises(PipelineError):
        ChatDocument.from_upload("diagram.png", b"not an image")


def test_rejected_pdf_retries_as_images(monkeypatch):
    from agent.chat_documents import ChatDocument, extract_documents
    from pipeline_generator.errors import PipelineError

    document = ChatDocument.from_upload("scheme.pdf", b"%PDF-1.7 data")
    client = Mock()
    client.generate_json.side_effect = [
        PipelineError("LLM_DOCUMENT_REJECTED", "rejected"), '{"content":"A → B"}'
    ]
    monkeypatch.setattr("agent.chat_documents.render_pdf", lambda data: [b"jpeg-page"])
    assert "A → B" in extract_documents([document], client)
    assert client.generate_json.call_args.args[1][1]["type"] == "image_url"


def test_polza_sends_pdf_with_parser_plugin():
    import httpx
    from agent.analyst.polza import PolzaLLMClient

    seen = []

    def handle(request):
        import json

        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    transport = httpx.MockTransport(handle)
    with httpx.Client(transport=transport) as http:
        client = PolzaLLMClient(api_key="test", model_name="google/gemini-3.8-flash", client=http)
        client.generate_json("read", [{"type": "file", "file": {"filename": "x.pdf", "file_data": "data:application/pdf;base64,JVBERi0="}}])
    assert seen[0]["plugins"][0]["id"] == "file-parser"
    assert "reasoning" not in seen[0]

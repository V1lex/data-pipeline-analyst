import base64
import json
from functools import partial
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from agent.analyst.polza import PolzaLLMClient
from api.app import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def document_chat(monkeypatch):
    requests = []
    replies = []
    repository = Mock()
    repository.begin_dialogue.return_value = (uuid4(), {})
    monkeypatch.setenv("POLZA_API_KEY", "test-key")
    monkeypatch.delenv("POLZA_MODEL", raising=False)
    monkeypatch.delenv("POLZA_DOCUMENT_MODEL", raising=False)

    def complete(request):
        requests.append(json.loads(request.content))
        reply = replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps(reply)},
        }]})

    with httpx.Client(transport=httpx.MockTransport(complete)) as transport:
        monkeypatch.setattr(
            "agent.analyst.polza.PolzaLLMClient", partial(PolzaLLMClient, client=transport)
        )
        app = create_app(repository=repository, builder=Mock())
        with TestClient(app) as client:
            yield client, repository, requests, replies


@pytest.mark.parametrize(
    ("text_model", "document_model"),
    [(None, None), ("deepseek/deepseek-v4.1-flash-1017", "google/document-model-override")],
)
def test_text_and_attachments_use_configured_polza_models(
    document_chat, monkeypatch, text_model, document_model
):
    client, _, requests, replies = document_chat
    if text_model:
        monkeypatch.setenv("POLZA_MODEL", text_model)
    if document_model:
        monkeypatch.setenv("POLZA_DOCUMENT_MODEL", document_model)
    graph = {"states": ["Start"], "transitions": []}
    replies.extend([graph, graph])
    project_url = f"/api/v1/projects/{uuid4()}"
    assert client.post(
        f"{project_url}/messages", json={"content": "/процесс Start"}
    ).status_code == 200
    assert client.post(
        f"{project_url}/process-documents",
        files={"file": ("diagram.pdf", b"%PDF-1.7\nexample")},
    ).status_code == 200
    assert [request["model"] for request in requests] == [
        text_model or "google/gemini-3.8-flash",
        document_model or "google/gemini-3.8-flash",
    ]
    assert "plugins" not in requests[0]
    assert requests[1]["plugins"] == [{"id": "file-parser", "pdf": {"engine": "native"}}]


def test_process_documents_api_sends_original_bytes_and_validates_reply(document_chat):
    client, repository, requests, replies = document_chat
    pdf = b"%PDF-1.7\nexample"
    png = bytes.fromhex("89504e470d0a1a0a") + b"example"
    replies.append({"states": ["ID", "Проверка"], "transitions": [
        {"source": "ID", "target": "Проверка"}, {"source": "Проверка", "target": "ID"},
    ]})
    response = client.post(
        f"/api/v1/projects/{uuid4()}/process-documents",
        files=[("file", ("Процесс.pdf", pdf)), ("file", ("scheme.png", png))],
    )
    assert response.status_code == 200
    assert response.json()["response"]["valid"] is False
    assert "цикл" in response.json()["response"]["message"]
    prompt, document, image = requests[0]["messages"][-1]["content"]
    assert prompt["type"] == "text"
    assert document["file"]["filename"] == "Процесс.pdf"
    assert document["file"]["file_data"] == "data:application/pdf;base64," + base64.b64encode(pdf).decode()
    assert image["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(png).decode()
    args = repository.commit_dialogue.call_args.kwargs
    assert args["user"] == "/процесс"
    assert args["attachments"] == [{"filename": "Процесс.pdf"}, {"filename": "scheme.png"}]
    repository.selected_source_files.assert_not_called()


def test_process_document_requires_matching_format_and_enforces_budget(document_chat, monkeypatch):
    client, _, requests, _ = document_chat
    url = f"/api/v1/projects/{uuid4()}/process-documents"
    assert client.post(url, files={"file": ("file.pdf", b"plain text")}).status_code == 422
    monkeypatch.setenv("SOURCE_MAX_BYTES", "10")
    assert client.post(url, files={"file": ("file.pdf", b"%PDF-" + b"x"*10)}).status_code == 422
    assert requests == []


def test_unreadable_document_requests_clarification(document_chat):
    client, _, _, replies = document_chat
    replies.append({"unreadable": True})
    response = client.post(f"/api/v1/projects/{uuid4()}/process-documents",
                           files={"file": ("photo.jpg", bytes.fromhex("ffd8ff") + b"example")})
    assert response.status_code == 200
    assert response.json()["response"]["valid"] is None


@pytest.mark.parametrize("status", [400, 502])
def test_pdf_is_resent_as_ordered_images_when_polza_cannot_process_it(
    document_chat, monkeypatch, status
):
    client, repository, requests, replies = document_chat
    graph = {"states": ["Start"], "transitions": []}
    replies.extend([status, graph])
    pdf = b"%PDF-1.7\nexample"
    png = bytes.fromhex("89504e470d0a1a0a") + b"example"

    def render(command, **kwargs):
        assert command[0] == "pdftoppm"
        assert Path(command[-2]).read_bytes() == pdf
        prefix = Path(command[-1])
        prefix.with_name("page-10.jpg").write_bytes(b"second page")
        prefix.with_name("page-2.jpg").write_bytes(b"first page")

    monkeypatch.setattr("agent.process_chat.subprocess.run", render)
    monkeypatch.setattr("agent.process_chat.verify_process", lambda graph: {"status": "PROPERTY_HOLDS"})
    response = client.post(
        f"/api/v1/projects/{uuid4()}/process-documents",
        data={"content": "Схема обработки"},
        files=[("file", ("diagram.pdf", pdf)), ("file", ("photo.png", png))],
    )

    assert response.status_code == 200
    assert response.json()["response"]["graph"] == graph
    assert len(requests) == 2
    first, second = requests
    assert first["model"] == second["model"]
    assert "plugins" in first and "plugins" not in second
    native_parts = first["messages"][-1]["content"]
    prompt, page_one, page_two, photo = second["messages"][-1]["content"]
    assert prompt == native_parts[0] and photo == native_parts[-1]
    for page, data in zip((page_one, page_two), (b"first page", b"second page"), strict=True):
        assert page["image_url"]["url"] == "data:image/jpeg;base64," + base64.b64encode(data).decode()
    assert repository.commit_dialogue.call_args.kwargs["attachments"] == [
        {"filename": "diagram.pdf"}, {"filename": "photo.png"},
    ]


@pytest.mark.parametrize("status, code", [(402, "LLM_QUOTA_EXCEEDED"), (429, "LLM_RATE_LIMITED")])
def test_pdf_is_not_resent_when_polza_hits_a_limit(document_chat, status, code):
    client, repository, requests, replies = document_chat
    replies.append(status)
    response = client.post(
        f"/api/v1/projects/{uuid4()}/process-documents",
        files={"file": ("diagram.pdf", b"%PDF-1.7\nexample")},
    )

    assert response.json()["error"]["code"] == code
    assert len(requests) == 1
    repository.commit_dialogue.assert_not_called()

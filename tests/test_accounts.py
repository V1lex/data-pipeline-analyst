from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


def test_registration_login_and_account_isolation(repository):
    from api.app import create_app

    legacy = repository.create_project("Старый диалог")
    with TestClient(create_app(repository=repository)) as first, TestClient(create_app(repository=repository)) as second:
        assert first.get('/api/v1/projects').status_code == 401
        response = first.post('/api/v1/auth/register', json={"name": "Анна", "email": "anna@example.com", "password": "MySecretPass12"})
        assert response.status_code == 201
        assert response.json()["name"] == "Анна"
        assert "httponly" in response.headers["set-cookie"].lower()
        with repository.connect() as connection:
            stored = connection.execute("SELECT password_hash FROM users WHERE email=%s", ("anna@example.com",)).fetchone()["password_hash"]
        assert "MySecretPass12" not in stored and stored.startswith("scrypt$")
        assert second.post('/api/v1/auth/register', json={"name": "Другая", "email": "ANNA@example.com", "password": "MySecretPass12"}).status_code == 409
        assert any(p["id"] == str(legacy) for p in first.get('/api/v1/projects').json())
        created = first.post('/api/v1/projects', json={"name": "Личный"}).json()["id"]
        assert second.post('/api/v1/auth/register', json={"name": "Борис", "email": "boris@example.com", "password": "AnotherPass12"}).status_code == 201
        assert second.get('/api/v1/projects').json() == []
        assert second.get(f'/api/v1/projects/{created}').status_code == 404
        assert second.patch(f'/api/v1/projects/{created}', json={"name": "Чужой"}).status_code == 404
        assert first.patch('/api/v1/auth/me', json={"name": "Анна Новая"}).json()["name"] == "Анна Новая"
        assert first.post('/api/v1/auth/logout').status_code == 200
        assert first.get('/api/v1/projects').status_code == 401
        assert first.post('/api/v1/auth/login', json={"email": "anna@example.com", "password": "неверный"}).status_code == 401
        assert first.post('/api/v1/auth/login', json={"email": "ANNA@example.com", "password": "MySecretPass12"}).status_code == 200


@pytest.mark.parametrize("email,password", [("not-mail", "GoodPassword12"), ("a@example.com", "short"), ("a@example.com", "onlylettersabcdef"), ("a@example.com", "123456789012")])
def test_registration_rejects_invalid_email_or_weak_password(repository, email, password):
    from api.app import create_app

    with TestClient(create_app(repository=repository)) as client:
        response = client.post('/api/v1/auth/register', json={"name": "Name", "email": email, "password": password})
        assert response.status_code == 422


def test_cross_account_specification_is_not_accessible(repository):
    from api.app import create_app

    with TestClient(create_app(repository=repository)) as first, TestClient(create_app(repository=repository)) as second:
        first.post('/api/v1/auth/register', json={"name": "A", "email": "a@example.com", "password": "Password1234"})
        second.post('/api/v1/auth/register', json={"name": "B", "email": "b@example.com", "password": "Password1234"})
        project = first.post('/api/v1/projects', json={"name": "Private"}).json()["id"]
        specification = uuid4()
        with repository.connect() as connection:
            connection.execute("INSERT INTO specifications(id,project_id,version,spec_json,status) VALUES (%s,%s,1,'{}'::jsonb,'DRAFT')", (specification, project))
        assert second.get(f'/api/v1/specifications/{specification}').status_code == 404
        assert second.get(f'/api/v1/specifications/{specification.hex}').status_code == 404
        assert second.post(f'/api/v1/specifications/{specification}/approve').status_code == 404


def test_authorization_rejects_noncanonical_uuid_and_cross_origin(repository):
    from api.app import create_app

    with TestClient(create_app(repository=repository)) as first, TestClient(create_app(repository=repository)) as second:
        assert first.post('/api/v1/auth/register', headers={"origin": "https://evil.example"}, json={"name": "A", "email": "a@example.com", "password": "Password1234"}).status_code == 403
        first.post('/api/v1/auth/register', json={"name": "A", "email": "a@example.com", "password": "Password1234"})
        second.post('/api/v1/auth/register', json={"name": "B", "email": "b@example.com", "password": "Password1234"})
        project = first.post('/api/v1/projects', json={"name": "Secret"}).json()["id"]
        assert second.get(f'/api/v1/projects/{project.replace("-", "")}').status_code == 404
        assert first.post('/api/v1/projects', headers={"origin": "https://evil.example"}, json={"name": "Injected"}).status_code == 403


def test_login_rate_limit(repository):
    from api.app import create_app

    with TestClient(create_app(repository=repository)) as client:
        client.post('/api/v1/auth/register', json={"name": "A", "email": "a@example.com", "password": "Password1234"})
        for _ in range(10):
            assert client.post('/api/v1/auth/login', json={"email": "a@example.com", "password": "wrong"}).status_code == 401
        assert client.post('/api/v1/auth/login', json={"email": "a@example.com", "password": "wrong"}).status_code == 429

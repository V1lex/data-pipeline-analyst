import os
from uuid import uuid4

import psycopg
import pytest
from pipeline_generator.storage import PostgresRepository
from psycopg import sql


@pytest.fixture
def empty_schema():
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is required")
    name = "test_migration_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
    try:
        yield PostgresRepository(dsn, schema=name)
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def test_alembic_is_single_schema_owner(empty_schema):
    from db.migrations import upgrade

    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    empty_schema.migrate()  # repeat is an Alembic no-op
    project = empty_schema.create_project("MVP")
    with empty_schema.connect() as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchone()
        assert (
            con.execute("SELECT name FROM projects WHERE id=%s", (project,)).fetchone()["name"]
            == "MVP"
        )


def test_accounts_upgrade_preserves_and_assigns_existing_projects(empty_schema):
    from api.app import create_app
    from db.migrations import upgrade
    from fastapi.testclient import TestClient

    upgrade(empty_schema.dsn, schema=empty_schema.schema, revision="20261121_ingestion_rules")
    project = empty_schema.create_project("Старый диалог")
    empty_schema.migrate()
    with TestClient(create_app(repository=empty_schema)) as client:
        response = client.post("/api/v1/auth/register", json={"name": "Владелец", "email": "owner@example.com", "password": "Password1234"})
        assert response.status_code == 201
        assert any(item["id"] == str(project) for item in client.get("/api/v1/projects").json())


def test_ingestion_rule_migration_preserves_previous_events(empty_schema):
    from db.migrations import upgrade

    upgrade(empty_schema.dsn, schema=empty_schema.schema, revision="20261121_file_ingestion")
    project = empty_schema.create_project("Previous version")
    source = empty_schema.store_source_file(project, "data.csv", b"x\n1\n", {}, max_files=1)
    event_id = uuid4()
    with empty_schema.connect() as con:
        con.execute(
            """INSERT INTO file_ingestion_events(id,project_id,technical_id,source_id,required_columns,branch,status,validation)
               VALUES (%s,%s,'before',%s,'["x"]','NEW_VALID','SUCCESS','{"valid":true}')""",
            (event_id, project, source),
        )
    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    with empty_schema.connect() as con:
        event = con.execute(
            "SELECT * FROM file_ingestion_events WHERE id=%s", (event_id,)
        ).fetchone()
    assert event["rules"] == []
    assert event["validation"] == {"valid": True}


def test_upgrade_preserves_initial_data_without_inventing_context(empty_schema):
    from db.migrations import upgrade

    upgrade(empty_schema.dsn, schema=empty_schema.schema, revision="12a5814e76d1")
    project, spec = uuid4(), uuid4()
    with empty_schema.connect() as con:
        con.execute("INSERT INTO projects VALUES (%s,'Legacy',NULL,now())", (project,))
        con.execute(
            "INSERT INTO specifications VALUES (%s,%s,1,'{}','confirmed',now())", (spec, project)
        )
    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    row = empty_schema.get_specification(spec)
    assert row["status"] == "APPROVED"
    assert row["context_json"] is None


def test_dialogue_lease_prevents_concurrent_turns_and_persists_atomically(repository):
    from pipeline_generator.errors import PipelineError

    project = repository.create_project("Chat")
    lease, snapshot = repository.begin_dialogue(project)
    assert snapshot == {}
    with pytest.raises(PipelineError, match=".*") as failure:
        repository.begin_dialogue(project)
    assert failure.value.code == "DIALOGUE_BUSY"
    repository.commit_dialogue(project, lease, {"history": []}, user="Hello", assistant="Hi")
    assert [m["content"] for m in repository.list_messages(project)] == ["Hello", "Hi"]
    lease, snapshot = repository.begin_dialogue(project)
    assert snapshot == {"history": []}
    repository.abort_dialogue(project, lease)


def test_unversioned_populated_schema_is_refused_without_data_loss(empty_schema):
    from db.migrations import upgrade

    with empty_schema.connect() as con:
        con.execute("CREATE TABLE projects (id integer PRIMARY KEY, name text)")
        con.execute("INSERT INTO projects VALUES (1,'Preserve me')")
    with pytest.raises(RuntimeError, match="Unversioned existing pipeline schema"):
        upgrade(empty_schema.dsn, schema=empty_schema.schema)
    with empty_schema.connect() as con:
        assert con.execute("SELECT name FROM projects").fetchone()["name"] == "Preserve me"
        assert (
            con.execute("SELECT to_regclass('alembic_version') as version").fetchone()["version"]
            is None
        )


def test_status_upgrade_preserves_legacy_verdict_and_immutability(empty_schema):
    from db.migrations import upgrade

    upgrade(empty_schema.dsn, schema=empty_schema.schema, revision="20261101_mvp")
    project = empty_schema.create_project("Legacy")
    spec_id, run_id = uuid4(), uuid4()
    with empty_schema.connect() as con:
        con.execute(
            "INSERT INTO specifications (id, project_id, version, spec_json, status) VALUES (%s,%s,1,'{}','APPROVED')",
            (spec_id, project),
        )
        con.execute(
            "INSERT INTO verification_runs (id, spec_id, status, finished_at, result_json) VALUES (%s,%s,'FINISHED',now(),%s::jsonb)",
            (run_id, spec_id, '{"status":"ENGINE_ERROR","engine":"TLC","error":"legacy"}'),
        )
    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    with empty_schema.connect() as con:
        result = con.execute(
            "SELECT result_json FROM verification_runs WHERE id=%s", (run_id,)
        ).fetchone()["result_json"]
        assert result == {"status": "INFRASTRUCTURE_ERROR", "engine": "TLC", "error": "legacy"}
        with pytest.raises(psycopg.Error, match="immutable"):
            con.execute("UPDATE verification_runs SET result_json='{}' WHERE id=%s", (run_id,))


def test_upgrade_recovers_preexisting_running_verification(empty_schema):
    from db.migrations import upgrade

    upgrade(empty_schema.dsn, schema=empty_schema.schema, revision="20261120_check_status")
    project = empty_schema.create_project("Previous deployment")
    spec_id, run_id = uuid4(), uuid4()
    with empty_schema.connect() as con:
        con.execute(
            "INSERT INTO specifications (id,project_id,version,spec_json,status) VALUES (%s,%s,1,'{}','APPROVED')",
            (spec_id, project),
        )
        con.execute(
            "INSERT INTO verification_runs (id,spec_id,status) VALUES (%s,%s,'RUNNING')",
            (run_id, spec_id),
        )
    upgrade(empty_schema.dsn, schema=empty_schema.schema)
    reclaimed = empty_schema.claim_verification()
    assert reclaimed["id"] == run_id
    assert reclaimed["lease_token"] is not None

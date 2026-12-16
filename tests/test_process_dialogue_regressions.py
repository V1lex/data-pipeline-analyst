from unittest.mock import Mock
from uuid import uuid4

from agent.analyst.models import AnalystResponse, ClarificationQuestion, QuestionCategory
from agent.analyst.session import AnalystSession
from agent.process_graph import ProcessGraph
from agent.process_verification import build_process_model
from agent.workflow import AnalystWorkflow, _demo_suggestions, _requests_process_graph_change
from pipeline_generator.models import GeneratedCode


def graph_and_model():
    graph = {"states": ["Начало", "Конец"], "transitions": [{"source": "Начало", "target": "Конец"}]}
    return graph, build_process_model(ProcessGraph.model_validate(graph))


def test_process_session_does_not_inject_pipeline_questions():
    client = Mock()
    client.generate_response.return_value = AnalystResponse(message="Понял.", is_complete=False)
    session = AnalystSession(llm_client=client)
    session.process_mode = True
    session.current_draft = {"sources": [{"id": "input", "name": "input"}], "steps": [], "sinks": []}
    response = session.send_message("выбери сам")
    assert response.clarification_questions == []


def test_process_session_does_not_publish_a_tabular_draft():
    client = Mock()
    client.generate_response.return_value = AnalystResponse(
        message="Уточните условие.", is_complete=False,
        draft={"sources": [{"id": "fictional", "name": "fictional"}], "steps": [], "sinks": []},
    )
    session = AnalystSession(llm_client=client)
    session.process_mode = True
    result = session.send_message("Опиши процесс")
    assert result.draft is None
    assert not session.current_draft


def test_repeated_questions_do_not_block_delegation_after_verified_process():
    graph, formal = graph_and_model()
    question = "Где хранится информация о ранее загруженных файлах?"
    repo, client = Mock(), Mock()
    repo.begin_dialogue.return_value = (uuid4(), {
        "history": [{"role": "model", "content": question}],
        "process_graph": graph, "formal_model": formal,
        "process_approved": True, "process_verification": {"status": "PROPERTY_HOLDS"},
    })
    repo.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(
        message=question, is_complete=False,
        clarification_questions=[ClarificationQuestion(category=QuestionCategory.SOURCES, question=question)],
    )
    result = AnalystWorkflow(repo, client, Mock()).send(
        uuid4(), "выбери всё сам для теста, только amount > 100 сделай"
    )
    saved = repo.commit_dialogue.call_args.args[2]
    assert not result["response"]["clarification_questions"]
    assert "Получить код" in result["response"]["message"]
    assert saved["process_approved"] and saved["formal_model"] == formal
    assert saved["history"][-2]["content"].endswith("amount > 100 сделай")


def test_repeated_readiness_questions_pass_delegated_example_to_generator():
    graph, formal = graph_and_model()
    repo, client, generator = Mock(), Mock(), Mock()
    repo.begin_dialogue.return_value = (uuid4(), {
        "history": [{"role": "user", "content": "выбери всё сам для теста, amount > 100"}],
        "process_graph": graph, "formal_model": formal, "process_approved": True,
        "process_verification": {"status": "PROPERTY_HOLDS", "run_id": str(uuid4())},
    })
    client.generate_response.return_value = AnalystResponse(
        message="Уточните", is_complete=False,
        clarification_questions=[ClarificationQuestion(category=QuestionCategory.SOURCES, question="Какой формат файла?")],
    )
    generator.generate.return_value = GeneratedCode(filename="process.py", content="print(1)", requirements=[], notes=[], provider="test", model="test")
    result = AnalystWorkflow(repo, client, Mock()).generate_process_code(uuid4(), generator)
    assert result["filename"] == "process.py"
    assert "amount > 100" in generator.generate.call_args.args[0].approved_requirements


def test_distinguishes_graph_edit_from_code_requirement():
    assert _requests_process_graph_change("перестрой названия в схеме на русском")
    assert not _requests_process_graph_change("выбери сам, amount > 100 сделай только")


def test_rename_saves_model_and_requires_new_approval():
    graph, formal = graph_and_model()
    translated = {"states": ["Старт", "Конец"], "transitions": [{"source": "Старт", "target": "Конец"}]}
    repo, client = Mock(), Mock()
    repo.begin_dialogue.return_value = (uuid4(), {
        "process_graph": graph, "formal_model": formal, "process_approved": True,
        "process_verification": {"status": "PROPERTY_HOLDS"},
    })
    repo.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(
        message="Название изменено.", is_complete=True, process_graph=translated, formal_model=formal,
    )
    AnalystWorkflow(repo, client, Mock()).send(uuid4(), "переименуй Начало в Старт")
    saved = repo.commit_dialogue.call_args.args[2]
    assert saved["process_graph"]["states"][0] == "Старт"
    assert saved["formal_model"] == formal
    assert not saved["process_approved"] and saved["process_verification"] is None


def test_delegated_demo_suggestions_do_not_require_confirmation():
    graph, formal = graph_and_model()
    repo, client = Mock(), Mock()
    repo.begin_dialogue.return_value = (uuid4(), {
        "history": [
            {"role": "user", "content": "Сгенерируй PySpark-код по этой схеме."},
            {"role": "model", "content": "Уточните формат файла, критерий дубликата, правила валидации и хранилище."},
        ],
        "process_graph": graph, "formal_model": formal,
        "process_approved": True,
        "process_verification": {"status": "PROPERTY_HOLDS", "run_id": str(uuid4())},
    })
    repo.selected_source_files.return_value = []
    client.generate_response.return_value = AnalystResponse(
        message="Выбраны демонстрационные допущения: CSV, salary > 100000, Parquet.",
        is_complete=False,
        process_graph=graph,
        formal_model=formal,
        clarification_questions=[
            ClarificationQuestion(
                step_id="validation_step", field_name="column_name", value="salary",
                category=QuestionCategory.FIELDS,
                question="Какое точное название имеет колонка с зарплатой в исходном CSV?",
                suggestion="salary",
            ),
            ClarificationQuestion(
                step_id="duplicate_check_step", field_name="dedup_key", value="filename",
                category=QuestionCategory.BUSINESS_RULES,
                question="Верно ли использовать имя файла как уникальный ключ для проверки дубликатов?",
                suggestion="Да, использовать имя файла",
            ),
        ],
    )
    result = AnalystWorkflow(repo, client, Mock()).send(
        uuid4(),
        "Придумай сам для теста: CSV из папки uploads, зарплата больше 100000, результат в Parquet.",
    )
    response = result["response"]
    assert response["clarification_questions"] == []
    assert "salary" in response["message"]
    assert "Да, использовать имя файла" in response["message"]
    assert "Получить код" in response["message"]
    saved = repo.commit_dialogue.call_args.args[2]
    assert saved["last_response"]["clarification_questions"] == []
    assert saved["process_approved"] and saved["process_verification"]["status"] == "PROPERTY_HOLDS"


def test_readiness_accepts_new_confirmation_suggestions_after_delegation():
    graph, formal = graph_and_model()
    repo, client, generator = Mock(), Mock(), Mock()
    repo.begin_dialogue.return_value = (uuid4(), {
        "history": [
            {"role": "user", "content": "Придумай сам для теста: CSV, зарплата > 100000, Parquet."},
        ],
        "process_graph": graph, "formal_model": formal, "process_approved": True,
        "process_verification": {"status": "PROPERTY_HOLDS", "run_id": str(uuid4())},
    })
    client.generate_response.side_effect = [
        AnalystResponse(
            message="Уточните название колонки.", is_complete=False,
            clarification_questions=[ClarificationQuestion(
                category=QuestionCategory.FIELDS,
                question="Какое название у колонки с зарплатой?",
                suggestion="salary",
            )],
        ),
        AnalystResponse(
            message="Уточните критерий дубликата.", is_complete=False,
            clarification_questions=[ClarificationQuestion(
                category=QuestionCategory.BUSINESS_RULES,
                question="Использовать имя файла как ключ дубликата?",
                suggestion="Да, использовать имя файла",
            )],
        ),
    ]
    generator.generate.return_value = GeneratedCode(
        filename="process.py", content="print(1)\n", requirements=[], notes=[],
        provider="test", model="test",
    )
    result = AnalystWorkflow(repo, client, Mock()).generate_process_code(uuid4(), generator)
    assert result["filename"] == "process.py"
    assert generator.generate.called


def test_demo_suggestions_require_every_question_to_have_a_concrete_value():
    assert _demo_suggestions([
        ClarificationQuestion(category=QuestionCategory.GENERAL, question="Что делать с секретом?"),
        ClarificationQuestion(category=QuestionCategory.GENERAL, question="Какой формат?", suggestion="CSV"),
    ]) is None

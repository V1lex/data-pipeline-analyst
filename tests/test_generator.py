"""Catches gate bypasses, lost version context and invalid model output acceptance."""

import json
import traceback
from uuid import UUID

import pytest
from pipeline_generator.errors import PipelineError
from pipeline_generator.generator import PySparkGenerator
from pipeline_generator.models import Completion, VerifiedContext


def context(**updates):
    data = {
        "spec_id": "00000000-0000-0000-0000-000000000001",
        "spec_version": 2,
        "verification_run_id": "00000000-0000-0000-0000-000000000002",
        "approved_requirements": "Read readings(sensor, value); average value by sensor; save Parquet.",
        "messages": [{"role": "user", "content": "Use mean, not sum."}],
        "behavioral_model": {
            "variables": [{"name": "done", "type": "boolean"}],
            "initial": {"done": False},
            "transitions": [{"name": "Finish", "effects": [{"set": ["done", True]}]}],
            "properties": [
                {"id": "P1", "type": "reachable", "expression": {"eq": [{"var": "done"}, True]}}
            ],
        },
        "verification_result": {
            "status": "PROPERTY_HOLDS",
            "engine": "TLC",
            "statistics": {"states_generated": 2, "distinct_states": 2, "depth": 1},
        },
        "target_environment": {"pyspark_version": "3.5.8", "extra_dependencies": []},
    }
    data.update(updates)
    return VerifiedContext.model_validate(data)


def response(**updates):
    data = {
        "status": "GENERATED",
        "answer": "Скрипт считает среднюю температуру по датчикам и сохраняет Parquet.",
        "filename": "sensor_mean.py",
        "content": "from pyspark.sql import SparkSession\n",
        "requirements": ["pyspark==3.5.8"],
        "notes": [],
        "questions": [],
    }
    data.update(updates)
    return json.dumps(data)


class FakeLlm:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def complete(self, system, user, response_schema):
        self.calls.append((system, json.loads(user), response_schema))
        item = next(self.responses)
        if isinstance(item, Exception):
            raise item
        return item


def completion(text=None, finish_reason="STOP"):
    return Completion(
        text=response() if text is None else text,
        finish_reason=finish_reason,
        provider="fake",
        model="test-only",
    )


def review(status, issues=None):
    return completion(json.dumps({"status": status, "issues": issues or []}))


def test_independent_review_receives_code_and_requirements_without_chat_history():
    author = FakeLlm(completion())
    judge = FakeLlm(review("PASS"))
    result = PySparkGenerator(author, judge=judge, retry_delay=0).generate(context())
    assert result.code_validation == "llm_reviewed"
    sent = judge.calls[0][1]
    assert sent["code"] == result.content
    assert sent["approved_requirements"] == context().approved_requirements
    assert "messages" not in sent and "source_files" not in sent
    assert any("не гарантирует" in note for note in result.notes)


def test_judge_issues_trigger_regeneration_and_second_review():
    author = FakeLlm(completion(), completion(response(content="print('fixed')\n")))
    judge = FakeLlm(review("FAIL", ["Отсутствует агрегация"]), review("PASS"))
    result = PySparkGenerator(author, judge=judge, retry_delay=0).generate(context())
    assert result.content == "print('fixed')\n"
    assert "Отсутствует агрегация" in author.calls[1][0]
    assert len(judge.calls) == 2


def test_long_review_issue_is_forwarded_to_generator():
    issue = "Проверьте обработку входного файла и результата валидации. " * 20
    author = FakeLlm(completion(), completion(response(content="print('fixed')\n")))
    judge = FakeLlm(review("FAIL", [issue]), review("PASS"))
    result = PySparkGenerator(author, judge=judge, retry_delay=0).generate(context())
    assert result.code_validation == "llm_reviewed"
    assert issue in author.calls[1][0]
    assert len(judge.calls) == 2


def test_judge_failure_or_unavailability_never_issues_unreviewed_code():
    for judge_response in [review("FAIL", ["Ошибка"])]:
        author = FakeLlm(completion())
        judge = FakeLlm(judge_response)
        with pytest.raises(PipelineError):
            PySparkGenerator(author, judge=judge, max_attempts=1, retry_delay=0).generate(context())


@pytest.mark.parametrize(
    "judge_response", [completion("not json"), PipelineError("LLM_TIMEOUT", "timeout")]
)
def test_keeps_generated_code_when_independent_review_is_unavailable(judge_response):
    result = PySparkGenerator(
        FakeLlm(completion()), judge=FakeLlm(judge_response), max_attempts=1, retry_delay=0
    ).generate(context())
    assert result.content == "from pyspark.sql import SparkSession\n"
    assert result.code_validation == "review_unavailable"
    assert any("не проверен" in note.lower() for note in result.notes)


def test_success_retains_exact_context_and_disclaimer():
    client = FakeLlm(completion())
    result = PySparkGenerator(client).generate(context())
    assert result.filename == "sensor_mean.py"
    assert result.answer == "Скрипт считает среднюю температуру по датчикам и сохраняет Parquet."
    assert result.code_validation == "not_performed"
    assert result.provider == "fake"
    assert any("не проверялась" in note for note in result.notes)
    sent = client.calls[0][1]
    assert sent["spec_version"] == 2
    assert sent["messages"] == [{"role": "user", "content": "Use mean, not sum."}]
    assert sent["approved_requirements"].startswith("Read readings")
    assert sent["verification_run_id"] == str(UUID(int=2))


@pytest.mark.parametrize(
    "status",
    [
        "MODEL_INVALID",
        "PROPERTY_VIOLATED",
        "TIMEOUT",
        "STATE_LIMIT_REACHED",
        "INFRASTRUCTURE_ERROR",
        "INFRASTRUCTURE_ERROR",
        "success",
        "UNKNOWN",
    ],
)
def test_only_overall_property_holds_can_generate(status):
    client = FakeLlm(completion())
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(client).generate(
            context(verification_result={"status": status, "engine": "TLC"})
        )
    assert error.value.code == "VERIFICATION_REQUIRED"
    assert client.calls == []


@pytest.mark.parametrize(
    "updates",
    [
        {"approved_requirements": " "},
        {"behavioral_model": {}},
        {"verification_result": {"status": "PROPERTY_HOLDS", "engine": "other"}},
        {"verification_result": {"status": "PROPERTY_HOLDS", "engine": "TLC"}},
    ],
)
def test_incomplete_or_untrusted_context_is_rejected(updates):
    client = FakeLlm(completion())
    with pytest.raises(PipelineError):
        PySparkGenerator(client).generate(context(**updates))
    assert client.calls == []


@pytest.mark.parametrize(
    ("text", "finish", "code"),
    [
        (response(), "MAX_TOKENS", "LLM_TRUNCATED"),
        (response(), "SAFETY", "LLM_BLOCKED"),
        (response(), "UNKNOWN", "LLM_BLOCKED"),
        ("not json", "STOP", "LLM_INVALID_RESPONSE"),
        (response(content=" \n"), "STOP", "EMPTY_CODE"),
        (response(filename="../../secret.py"), "STOP", "LLM_INVALID_RESPONSE"),
        (response(filename="evil\r\n.py"), "STOP", "LLM_INVALID_RESPONSE"),
        (response(content="x", requirements="pyspark"), "STOP", "LLM_INVALID_RESPONSE"),
        (response(unexpected="extra"), "STOP", "LLM_INVALID_RESPONSE"),
        (response(answer=" \n"), "STOP", "LLM_INVALID_RESPONSE"),
    ],
)
def test_invalid_responses_never_become_ready_code(text, finish, code):
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(FakeLlm(completion(text, finish))).generate(context())
    assert error.value.code == code


def test_clarification_is_returned_without_inventing_code():
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(
            FakeLlm(
                completion(
                    response(
                        status="NEEDS_CLARIFICATION",
                        answer="Уточните, как обработать пустые значения.",
                        filename="",
                        content="",
                        questions=["Which null policy?"],
                    )
                )
            )
        ).generate(context())
    assert error.value.code == "NEEDS_CLARIFICATION"
    assert error.value.details == {
        "answer": "Уточните, как обработать пустые значения.",
        "questions": ["Which null policy?"],
    }


def test_text_and_code_are_both_forwarded_from_llm_without_rewriting():
    answer = (
        "Данные отфильтрованы, затем посчитано среднее. Запустите скрипт с путями CSV и Parquet."
    )
    code = "# Arbitrary model-authored PySpark, no operation templates\nfrom pyspark.sql import functions as F\n"
    generated = PySparkGenerator(
        FakeLlm(completion(response(answer=answer, content=code)))
    ).generate(context())
    assert generated.answer == answer
    assert generated.content == code


def test_generation_retries_known_invalid_spark_encoding_and_save_mode():
    bad = 'df = spark.read.option("encoding", "utf-8-sig").csv(path)\ndf.write.mode("error_if_exists").parquet(out)'
    good = 'df = spark.read.option("encoding", "UTF-8").csv(path)\ndf.write.mode("errorifexists").parquet(out)'
    client = FakeLlm(completion(response(content=bad)), completion(response(content=good)))
    generated = PySparkGenerator(client, retry_delay=0).generate(context())
    assert generated.content == good
    assert len(client.calls) == 2
    assert "utf-8-sig" in client.calls[1][0]


def test_generation_retries_python_syntax_error():
    client = FakeLlm(
        completion(response(content="def broken(:\n    pass\n")),
        completion(response(content="def fixed():\n    pass\n")),
    )
    result = PySparkGenerator(client, retry_delay=0).generate(context())
    assert result.content == "def fixed():\n    pass\n"
    assert len(client.calls) == 2
    assert "синтакс" in client.calls[1][0].lower()


def test_generation_rejects_repeated_python_syntax_error():
    bad = completion(response(content="def broken(:\n    pass\n"))
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(FakeLlm(bad, bad), retry_delay=0).generate(context())
    assert error.value.code == "LLM_INVALID_RESPONSE"


def test_generation_refuses_repeated_invalid_spark_options():
    bad = 'df.write.mode("error_if_exists").parquet(out)'
    client = FakeLlm(completion(response(content=bad)), completion(response(content=bad)))
    with pytest.raises(PipelineError, match="LLM_INVALID_RESPONSE"):
        PySparkGenerator(client, retry_delay=0).generate(context())


def test_generation_checks_csv_keyword_options():
    bad = 'df = spark.read.csv(path, encoding="utf-8-sig")\ndf.write.parquet(out, mode="error_if_exists")'
    good = (
        'df = spark.read.csv(path, encoding="UTF-8")\ndf.write.parquet(out, mode="errorifexists")'
    )
    client = FakeLlm(completion(response(content=bad)), completion(response(content=good)))
    assert PySparkGenerator(client, retry_delay=0).generate(context()).content == good


def test_transient_errors_are_bounded_and_can_recover():
    client = FakeLlm(
        PipelineError("LLM_TRANSIENT_ERROR", "Retry later", retryable=True), completion()
    )
    assert (
        PySparkGenerator(client, max_attempts=2, retry_delay=0).generate(context()).filename
        == "sensor_mean.py"
    )
    assert len(client.calls) == 2


def test_auth_and_invalid_output_are_not_retried():
    client = FakeLlm(PipelineError("LLM_AUTH_ERROR", "Check key"), completion())
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(client, max_attempts=2, retry_delay=0).generate(context())
    assert error.value.code == "LLM_AUTH_ERROR"
    assert len(client.calls) == 1


def test_validation_diagnostic_does_not_echo_model_response():
    marker = "FAKE_SECRET_NEVER_LOG"
    generator = PySparkGenerator(FakeLlm(completion(response(unexpected=marker))))
    with pytest.raises(PipelineError) as error:
        generator.generate(context())
    assert marker not in "".join(traceback.format_exception(error.value))


def test_exhausted_transient_retries_stop_before_third_call():
    client = FakeLlm(
        PipelineError("LLM_TRANSIENT_ERROR", "Temporary", retryable=True),
        PipelineError("LLM_TRANSIENT_ERROR", "Temporary", retryable=True),
        completion(),
    )
    with pytest.raises(PipelineError) as error:
        PySparkGenerator(client, max_attempts=2, retry_delay=0).generate(context())
    assert error.value.code == "LLM_TRANSIENT_ERROR"
    assert len(client.calls) == 2

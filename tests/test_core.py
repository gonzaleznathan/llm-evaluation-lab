import json

import pytest

from src import config
from src.core import datasets
from src.core.evaluators import evaluate, parse_number, strict_equal
from src.core.fixtures import generate_cases
from src.schemas import Case, Status


def make(kind="exact_match", expected="Yes", cfg=None, **extra):
    row = dict(case_id="c1", category="classification", input="q", expected=expected, evaluator_type=kind,
               evaluator_config=cfg or {})
    return Case(**(row | extra))


def upload(rows, name="d.jsonl"):
    return datasets.parse_upload(name, "\n".join(json.dumps(r) for r in rows).encode())


GOOD = make().model_dump(mode="json")


def test_shipped_fixture_is_valid_and_reproducible():
    shipped = datasets.load_fixture()
    assert len({c.case_id for c in shipped.cases}) == len(shipped.cases) >= 60
    assert len({c.input for c in shipped.cases}) == len(shipped.cases)
    assert len(datasets.category_counts(shipped.cases)) >= 3
    assert datasets.dataset_hash(generate_cases(config.FIXTURE_SEED)) == shipped.dataset_hash
    tags = {t for c in shipped.cases for t in c.tags}
    assert {"malformed_json", "ambiguous", "mixed_case", "whitespace"} <= tags


def test_gold_answers_score_as_correct():
    for case in datasets.load_fixture().cases:
        reply = case.expected if isinstance(case.expected, str) else json.dumps(case.expected)
        assert evaluate(case, reply).status is Status.CORRECT, case.case_id


def test_hash_ignores_order_but_not_content():
    a, b = make(), make(case_id="c2")
    assert datasets.dataset_hash([a, b]) == datasets.dataset_hash([b, a])
    assert datasets.dataset_hash([a]) != datasets.dataset_hash([make(expected="No")])


@pytest.mark.parametrize("rows,message", [
    ([GOOD, GOOD], "duplicate of 'c1' at Line 1"),
    ([GOOD | {"category": "poetry"}], "Line 1, category"),
    ([{k: v for k, v in GOOD.items() if k != "input"}], "Line 1, input: Field required"),
    ([GOOD | {"surprise": 1}], "surprise"),
    ([GOOD | {"evaluator_type": "numeric_tolerance"}], "finite number"),
    ([GOOD | {"evaluator_config": {"lowercase": "maybe"}}], "lowercase"),
    ([GOOD | {"input": "x" * (config.MAX_INPUT_BYTES + 1)}], "larger than"),
    ([], "no cases"),
    ([[1, 2]], "Line 1"),
])
def test_bad_datasets_are_rejected_with_location(rows, message):
    with pytest.raises(datasets.DatasetError, match=message):
        upload(rows)


@pytest.mark.parametrize("name,content,message", [
    ("d.txt", b"x", "Unsupported file type"),
    ("d.jsonl", b"{oops", "Line 1: not valid JSON"),
    ("d.jsonl", b"\xff\xfe", "not UTF-8"),
    ("d.jsonl", b"x" * (config.MAX_UPLOAD_BYTES + 1), "larger than"),
    ("d.csv", b"case_id,input\n1,2", "header is missing"),
    ("d.csv", b"", "header is missing"),
    ("d.csv", b"case_id,category,input,expected,evaluator_type\na,classification", "different number of columns"),
])
def test_bad_files_are_rejected(name, content, message):
    with pytest.raises(datasets.DatasetError, match=message):
        datasets.parse_upload(name, content)


def test_csv_round_trip_types():
    text = ('case_id,category,input,expected,evaluator_type,evaluator_config,tags\n'
            'a,numeric_qa,"2, then 2?",4,numeric_tolerance,"{""atol"": 0.1}","[""x""]"\n'
            'b,classification,q,42,exact_match,,\n')
    a, b = datasets.parse_upload("d.csv", text.encode()).cases
    assert a.expected == 4 and a.tags == ["x"] and b.expected == "42"


@pytest.mark.parametrize("schema", [
    {"$ref": "http://example.invalid/x"}, {"type": "string", "pattern": "(a+)+$"},
    {"patternProperties": {"a": {}}}, {"type": "nonsense"},
])
def test_unsafe_or_invalid_schemas_are_rejected(schema):
    with pytest.raises(ValueError):
        make("json_schema", "x", {"json_schema": schema})


def test_schema_property_may_be_named_pattern():
    schema = {"type": "object", "properties": {"pattern": {"type": "string"}}}
    make("json_schema", {"pattern": "x"}, {"json_schema": schema})


def test_exact_match_uses_only_configured_normalization():
    loose = {"lowercase": True, "collapse_whitespace": True, "strip_trailing_punctuation": True}
    assert evaluate(make(expected="Very Good", cfg=loose), "  very   GOOD. ").passed
    assert evaluate(make(expected="Very Good"), "very good").status is Status.WRONG
    assert evaluate(make(expected="Very Good", cfg=loose), "bad").status is Status.WRONG
    assert evaluate(make(), "  \n").status is Status.INVALID


@pytest.mark.parametrize("text,value", [
    ("42", 42), (" -1,234.50 ", -1234.5), ("$1,000", 1000), ("-$5", -5), ("1e3", 1000), (".5", 0.5),
    ("42 dollars", None), ("The answer is 42", None), ("1,23", None), ("nan", None), ("inf", None), ("1e999", None),
    ("", None), ("--5", None), ("$", None), (".", None),
])
def test_number_parsing(text, value):
    assert parse_number(text) == value


def test_numeric_tolerance_takes_larger_allowance():
    case = make("numeric_tolerance", 100, {"atol": 0.5, "rtol": 0.01})
    assert evaluate(case, "101").status is Status.CORRECT
    assert evaluate(case, "101.01").status is Status.WRONG
    assert evaluate(case, "about 100").status is Status.INVALID
    assert evaluate(make("numeric_tolerance", 0, {"rtol": 0.5}), "0.1").status is Status.WRONG


SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}


@pytest.mark.parametrize("reply,status,valid", [
    ('{"n": 5}', Status.CORRECT, True), ('```json\n{"n": 5}\n```', Status.CORRECT, True),
    ('{"n": 6}', Status.WRONG, True), ('{"n": "5"}', Status.INVALID, False), ("{}", Status.INVALID, False),
    ('{"n": 5', Status.INVALID, False), ('{"n": NaN}', Status.INVALID, False),
    ('Sure! {"n": 5}', Status.INVALID, False), ("[" * 100_000, Status.INVALID, False),
])
def test_json_schema_and_field_equality(reply, status, valid):
    cfg = {"json_schema": SCHEMA, "compare_fields": ["n"], "allow_code_fence": True}
    result = evaluate(make("json_schema", {"n": 5}, cfg), reply)
    assert (result.status, result.schema_valid) == (status, valid)


def test_schema_only_pass_is_described_as_structure_only():
    result = evaluate(make("json_schema", {"n": 5}, {"json_schema": SCHEMA}), '{"n": 999}')
    assert result.passed and "structure only" in result.reason


def test_strict_equal_separates_booleans_from_numbers():
    assert strict_equal(5, 5.0) and not strict_equal(True, 1) and not strict_equal({"a": [1]}, {"a": [True]})

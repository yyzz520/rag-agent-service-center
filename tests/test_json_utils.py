from app.rag.json_utils import extract_json


def test_extracts_json_with_surrounding_text_and_braces():
    text = '说明 {"a": {"b": 2}} 尾随 {"c": 3}'
    assert extract_json(text) == {"a": {"b": 2}}
    assert extract_json('```json\n{"steps": []}\n```') == {"steps": []}


def test_returns_none_for_invalid_or_missing_json():
    assert extract_json("没有 JSON") is None
    assert extract_json("{not json}") is None
    assert extract_json(None) is None

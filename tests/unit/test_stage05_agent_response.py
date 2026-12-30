from aura.ai.agent_response import (
    ISSUE_EMPTY_RESPONSE,
    ISSUE_INVALID_TOOL_ARGUMENTS,
    ISSUE_MALFORMED_TOOL_CALL,
    ISSUE_TRUNCATED_TOOL_CALL,
    inspect_assistant_response,
)


def test_empty_response_is_reported() -> None:
    issues = inspect_assistant_response("   \n")
    assert [issue.kind for issue in issues] == [ISSUE_EMPTY_RESPONSE]
    assert "without producing any assistant text" in issues[0].message


def test_raw_tool_call_as_whole_answer_is_flagged_not_executed() -> None:
    text = '{"name": "Create", "arguments": {"todos": [{"content": "x"}]}}'
    issues = inspect_assistant_response(text)
    assert [issue.kind for issue in issues] == [ISSUE_MALFORMED_TOOL_CALL]
    assert issues[0].tool_name == "Create"
    assert "not executed" in issues[0].message


def test_fenced_raw_tool_call_is_flagged() -> None:
    text = '```json\n{"tool": "read_file", "arguments": {"path": "README.md"}}\n```'
    issues = inspect_assistant_response(text)
    assert [issue.kind for issue in issues] == [ISSUE_MALFORMED_TOOL_CALL]
    assert issues[0].tool_name == "read_file"


def test_missing_arguments_is_invalid_tool_call() -> None:
    issues = inspect_assistant_response('{"name": "read_file"}')
    assert issues and issues[0].kind == ISSUE_INVALID_TOOL_ARGUMENTS
    assert "invalid" in issues[0].message


def test_arguments_must_be_object_or_json_string() -> None:
    issues = inspect_assistant_response('{"name": "read_file", "arguments": "not json"}')
    assert issues and issues[0].kind == ISSUE_INVALID_TOOL_ARGUMENTS
    issues = inspect_assistant_response('{"name": "read_file", "arguments": [1, 2]}')
    assert issues and issues[0].kind == ISSUE_INVALID_TOOL_ARGUMENTS


def test_empty_name_is_invalid_tool_call() -> None:
    issues = inspect_assistant_response('{"name": "", "arguments": {"path": "a"}}')
    assert issues and issues[0].kind == ISSUE_MALFORMED_TOOL_CALL


def test_truncated_tool_call_json_is_flagged() -> None:
    issues = inspect_assistant_response('{"name": "read_file", "arguments": {"path": ')
    assert [issue.kind for issue in issues] == [ISSUE_TRUNCATED_TOOL_CALL]


def test_normal_text_wins() -> None:
    assert inspect_assistant_response("OK") == []
    assert inspect_assistant_response('The JSON sample {"name": "x", "arguments": {}} is valid.') == []

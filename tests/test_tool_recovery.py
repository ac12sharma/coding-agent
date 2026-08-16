"""Tolerant tool-call recovery tests.

The first four fixtures are VERBATIM outputs captured from a live qwen2.5-coder:3b run
(2026-07-11): the model emitted well-formed calls in the text channel while the structured
tool_calls field stayed null. Recovery must lift these; it must NOT invent calls from prose
or accept tools we never advertised.
"""

from codeagent.agent.tools import TOOLS
from codeagent.models.llm import parse_ollama_response, recover_tool_calls, tool_names

NAMES = tool_names(TOOLS)

# --- verbatim from the live 3B model ---
LIVE_STEP1 = '{"name": "list_files", "arguments": {}}'
LIVE_STEP2 = '{"name": "read_file", "arguments": {"path": "mathkit/stats.py"}}'
LIVE_STEP3 = '```json\n{\n  "name": "search",\n  "arguments": {\n    "query": "median"\n  }\n}\n```'
LIVE_STEP4 = (
    '```json\n{\n  "name": "edit",\n  "arguments": {\n    "path": "mathkit/stats.py",\n'
    '    "old_str": "def median(nums):\\\\n    nums.sort()",\n'
    '    "new_str": "def median(nums):\\\\n    values = sorted(nums)"\n  }\n}\n```'
)


def test_recovers_bare_json():
    calls = recover_tool_calls(LIVE_STEP1, NAMES)
    assert len(calls) == 1
    assert calls[0].name == "list_files" and calls[0].arguments == {} and calls[0].recovered


def test_recovers_bare_json_with_args():
    (call,) = recover_tool_calls(LIVE_STEP2, NAMES)
    assert call.name == "read_file"
    assert call.arguments == {"path": "mathkit/stats.py"}


def test_recovers_markdown_fenced_json():
    (call,) = recover_tool_calls(LIVE_STEP3, NAMES)
    assert call.name == "search"
    assert call.arguments == {"query": "median"}


def test_recovers_fenced_multiline_edit():
    (call,) = recover_tool_calls(LIVE_STEP4, NAMES)
    assert call.name == "edit"
    assert call.arguments["path"] == "mathkit/stats.py"
    assert "old_str" in call.arguments and "new_str" in call.arguments


# --- principled variants ---
def test_recovers_with_leading_prose():
    text = "I will read the file first.\n" + LIVE_STEP2
    (call,) = recover_tool_calls(text, NAMES)
    assert call.name == "read_file"


def test_recovers_single_quoted_python_dict():
    (call,) = recover_tool_calls("{'name': 'run_tests', 'arguments': {}}", NAMES)
    assert call.name == "run_tests"


def test_recovers_alternate_arg_key():
    (call,) = recover_tool_calls('{"name": "search", "parameters": {"query": "x"}}', NAMES)
    assert call.arguments == {"query": "x"}


def test_recovers_tool_call_xml_tag():
    text = '<tool_call>\n{"name": "list_files", "arguments": {}}\n</tool_call>'
    (call,) = recover_tool_calls(text, NAMES)
    assert call.name == "list_files"


def test_recovers_openai_style_nesting():
    text = '{"function": {"name": "run_tests", "arguments": {}}}'
    (call,) = recover_tool_calls(text, NAMES)
    assert call.name == "run_tests"


def test_first_valid_call_wins():
    text = LIVE_STEP1 + "\n" + LIVE_STEP2
    calls = recover_tool_calls(text, NAMES)
    assert len(calls) == 1 and calls[0].name == "list_files"


# --- must NOT recover ---
def test_rejects_unknown_tool_name():
    assert recover_tool_calls('{"name": "rm_rf", "arguments": {}}', NAMES) == []


def test_rejects_pure_prose():
    assert recover_tool_calls("The bug is in median(); I would fix the midpoint.", NAMES) == []


def test_rejects_json_without_tool_shape():
    assert recover_tool_calls('{"path": "mathkit/stats.py"}', NAMES) == []


# --- integration through parse_ollama_response ---
def test_parse_falls_back_to_recovery():
    data = {
        "message": {"content": LIVE_STEP1, "tool_calls": None},
        "prompt_eval_count": 612,
        "eval_count": 13,
    }
    r = parse_ollama_response(data, 1.0, "qwen2.5-coder:3b", NAMES)
    assert len(r.tool_calls) == 1
    assert r.tool_calls[0].name == "list_files" and r.tool_calls[0].recovered


def test_parse_prefers_native_tool_calls():
    data = {
        "message": {
            "content": LIVE_STEP2,  # decoy text — native field must win
            "tool_calls": [{"function": {"name": "run_tests", "arguments": {}}}],
        }
    }
    r = parse_ollama_response(data, 1.0, "m", NAMES)
    assert [tc.name for tc in r.tool_calls] == ["run_tests"]
    assert not r.tool_calls[0].recovered

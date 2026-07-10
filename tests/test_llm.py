from codeagent.models.llm import parse_ollama_response
from codeagent.models.pricing import cost_usd


def test_parse_tool_call_dict_args():
    data = {
        "model": "qwen2.5-coder:3b",
        "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"function": {"name": "read_file",
                                                 "arguments": {"path": "a.py"}}}]},
        "prompt_eval_count": 123, "eval_count": 45,
    }
    r = parse_ollama_response(data, 12.3, "qwen2.5-coder:3b")
    assert r.tool_calls[0].name == "read_file"
    assert r.tool_calls[0].arguments["path"] == "a.py"
    assert r.prompt_tokens == 123 and r.completion_tokens == 45
    assert r.total_tokens == 168


def test_parse_tool_call_string_args():
    data = {"message": {"content": "",
                        "tool_calls": [{"function": {"name": "search",
                                                     "arguments": "{\"query\": \"x\"}"}}]}}
    r = parse_ollama_response(data, 1.0, "m")
    assert r.tool_calls[0].arguments["query"] == "x"


def test_parse_no_tools():
    data = {"message": {"content": "just text"}, "prompt_eval_count": 5, "eval_count": 2}
    r = parse_ollama_response(data, 1.0, "m")
    assert r.tool_calls == [] and r.text == "just text"


def test_local_model_is_free():
    assert cost_usd("qwen2.5-coder:3b", 10_000, 5_000) == 0.0

from codeagent.agent.loop import Agent
from codeagent.agent.task import demo_solution_script, demo_task
from codeagent.models.llm import LLMResponse, MockClient, ToolCall
from codeagent.sandbox.runner import LocalRunner


def test_agent_solves_demo_with_mock():
    """Full loop end-to-end with the brain mocked: read -> edit -> run_tests -> solved."""
    task = demo_task()
    agent = Agent(MockClient(demo_solution_script()), runner=LocalRunner())
    result = agent.solve(task)
    assert result.solved
    assert "s[mid - 1]" in result.patch  # the real fix landed in the diff
    assert result.trace.tool_call_count >= 3
    assert result.trace.solved
    assert result.trace.stop_reason in ("tests_passed", "finished")


def test_agent_reports_unsolved_when_no_fix():
    """Self-verification must catch a 'finish' that didn't actually fix anything."""
    task = demo_task()
    script = [LLMResponse("giving up", [ToolCall("finish", {})], 10, 5, 1.0, "mock")]
    agent = Agent(MockClient(script), runner=LocalRunner())
    result = agent.solve(task)
    assert not result.solved
    assert result.patch.strip() == ""


def test_agent_stops_early_on_no_progress():
    """N consecutive steps without a usable tool call must stop the loop, not burn max_steps."""
    from codeagent.config import Config

    cfg = Config(no_progress_limit=3, max_steps=40)
    prose = [LLMResponse(f"thinking about it ({i})", [], 10, 5, 1.0, "mock") for i in range(10)]
    agent = Agent(MockClient(prose), cfg, runner=LocalRunner())
    result = agent.solve(demo_task())
    assert result.stop_reason == "no_progress"
    assert result.trace.steps == 3  # stopped at the limit, not at 40
    assert not result.solved


def test_no_progress_counter_resets_on_tool_call():
    """A usable call between empty steps resets the counter — no premature stop."""
    from codeagent.agent.task import demo_solution_script
    from codeagent.config import Config

    cfg = Config(no_progress_limit=3, max_steps=40)
    script = [
        LLMResponse("hmm", [], 10, 5, 1.0, "mock"),
        LLMResponse("hmm", [], 10, 5, 1.0, "mock"),
    ] + demo_solution_script()  # tool calls resume before the limit trips
    agent = Agent(MockClient(script), cfg, runner=LocalRunner())
    result = agent.solve(demo_task())
    assert result.solved
    assert result.stop_reason == "tests_passed"


def test_tool_search_uses_retriever_when_present():
    from codeagent.agent.tools import ToolExecutor
    from codeagent.models.llm import ToolCall

    class FakeChunk:
        path, start_line, end_line, kind, name = (
            "sessions.py",
            1,
            2,
            "function",
            "resolve_redirects",
        )
        text = "def resolve_redirects(self):\n    keep session headers"

    class FakeRetriever:
        def search(self, query, k=5, method="hybrid"):
            return [FakeChunk()]

    ex = ToolExecutor(workspace=None, runner=None, task=None, retriever=FakeRetriever())
    res = ex.execute(ToolCall("search", {"query": "headers"}))
    assert "sessions.py:1-2" in res.content and "resolve_redirects" in res.content


def test_trace_records_text_and_recovered_counts():
    task = demo_task()
    agent = Agent(MockClient(demo_solution_script()), runner=LocalRunner())
    result = agent.solve(task)
    assert all(c.text for c in result.trace.calls)  # response text captured for diagnosis
    assert result.trace.recovered_call_count == 0  # mock emits native calls

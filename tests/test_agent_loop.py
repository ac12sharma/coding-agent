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

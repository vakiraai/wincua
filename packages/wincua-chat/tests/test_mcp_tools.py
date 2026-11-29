from wincua_chat.mcp_tools import parse_json_tool_calls_for, plan_steps_from_text


def test_parse_mcp_tool_names():
    allowed = frozenset({"launch", "task_complete"})
    calls = parse_json_tool_calls_for(
        '{"actions":[{"tool":"launch","app":"calculator","title":"Calculator"}]}',
        allowed,
    )
    assert calls == [("launch", {"app": "calculator", "title": "Calculator"})]


def test_task_complete_step():
    allowed = frozenset({"task_complete"})
    steps = plan_steps_from_text('{"tool":"task_complete","message":"42 on screen"}', allowed)
    assert len(steps) == 1
    assert steps[0].kind == "tool"
    assert steps[0].name == "task_complete"
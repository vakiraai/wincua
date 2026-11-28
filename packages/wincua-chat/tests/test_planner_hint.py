from wincua_chat.runner import _planner_hint


def test_oom_hint_mentions_lighter_model():
    hint = _planner_hint(
        "ollama: HTTP 500: llama-server reported out-of-memory during startup: "
        "failed to allocate buffer of size 1288535040"
    )
    assert hint is not None
    assert "qwen2.5:7b" in hint
    assert "--model" in hint


def test_no_hint_for_generic_error():
    assert _planner_hint("something else") is None
import json

from wincua_chat.observation import observation_from_mcp_text


def test_observation_from_observe_json():
    payload = {
        "ok": True,
        "target": "Calculator",
        "elements": [{"id": "auto:num7Button", "role": "Button", "name": "Seven"}],
    }
    obs = observation_from_mcp_text(json.dumps(payload))
    assert obs.app.get("target") == "Calculator"
    assert obs.uia[0].element_id == "auto:num7Button"
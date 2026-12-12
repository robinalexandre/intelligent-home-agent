"""The coder's PermissionRequest hook (coder/permission_hook.py)."""

import io
import json

from coder import permission_hook

REQUEST = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {}}


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_it_asks_the_agent(monkeypatch, capsys):
    monkeypatch.delenv("LINEUP_RUNNER", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(REQUEST)))
    decision = {"hookSpecificOutput": {"decision": {"behavior": "allow"}}}
    monkeypatch.setattr(
        permission_hook.urllib.request,
        "urlopen",
        lambda *a, **k: Answer(json.dumps(decision).encode()),
    )
    permission_hook.main()
    assert json.loads(capsys.readouterr().out) == decision


def test_a_run_of_the_session_runner_is_left_to_its_own_hook(monkeypatch, capsys):
    monkeypatch.setenv("LINEUP_RUNNER", "1")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(REQUEST)))

    def never(*args, **kwargs):
        raise AssertionError("the chat must not be asked")

    monkeypatch.setattr(permission_hook.urllib.request, "urlopen", never)
    permission_hook.main()
    assert capsys.readouterr().out == ""

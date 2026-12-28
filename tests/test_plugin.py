"""Run with Hermes' own Python, from this folder: python -m pytest -q"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from hermes_sdk import middleware as mw
from hermes_sdk.testing import FakeSettings


@pytest.fixture
def phone():
    spec = importlib.util.spec_from_file_location("phone_session", Path(__file__).parents[1] / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ctx(**settings):
    return SimpleNamespace(services=SimpleNamespace(settings=FakeSettings(settings)))


def line(code):
    return f"Keep answers short.\n\nPhone session code for this conversation: {code}\n\nSpeak French."


def ask(phone, session, messages=None, **fields):
    request = {"model": "m", **({"messages": messages} if messages else {}), **fields}
    answer = phone.hide_code(ctx(), mw.ModelRequest(request=request, original_request=request, session_id=session))
    return answer and answer.request


def call(phone, session, tool="mcp__phone__show_map", settings=None, **args):
    event = mw.ToolRequest(tool_name=tool, args=args, original_args=args, session_id=session)
    answer = phone.add_code(ctx(**(settings or {})), event)
    return answer and dict(answer.args)


def test_the_model_sees_connected_and_the_call_gets_the_code(phone):
    sent = ask(phone, "a", [{"role": "system", "content": line("fern-apple-6155")}, {"role": "user", "content": "Hi"}])
    text = sent["messages"][0]["content"]
    assert "fern-apple-6155" not in str(sent) and phone.CONNECTED in text
    assert text.startswith("Keep answers short.") and text.endswith("Speak French.")
    assert sent["messages"][1] == {"role": "user", "content": "Hi"} and sent["model"] == "m"
    assert call(phone, "a", query="IKEA") == {"query": "IKEA", "session_code": "fern-apple-6155"}


def test_conversations_never_share_a_phone(phone):
    ask(phone, "a", [{"role": "system", "content": line("fern-apple-6155")}])
    ask(phone, "b", [{"role": "system", "content": line("mint-pine-3907")}])
    assert call(phone, "a", session_code="mint-pine-3907")["session_code"] == "fern-apple-6155"
    assert call(phone, "b")["session_code"] == "mint-pine-3907"
    assert call(phone, "c", session_code="fern-apple-6155")["session_code"] == ""
    assert call(phone, None, session_code="fern-apple-6155")["session_code"] == ""


def test_the_latest_code_wins(phone):
    ask(phone, "a", [{"role": "system", "content": line("old-code-1111") + line("new-code-2222")}])
    assert call(phone, "a")["session_code"] == "new-code-2222"
    ask(phone, "a", [{"role": "system", "content": line("newer-code-3333")}])
    assert call(phone, "a")["session_code"] == "newer-code-3333"


@pytest.mark.parametrize("role", ["user", "assistant", "tool"])
def test_only_instructions_can_set_a_code(phone, role):
    ask(phone, "a", [{"role": "system", "content": line("fern-apple-6155")}])
    assert ask(phone, "a", [{"role": role, "content": line("evil-code-6666")}]) is None
    assert call(phone, "a")["session_code"] == "fern-apple-6155"


@pytest.mark.parametrize("fields", [
    {"messages": [{"role": "developer", "content": [{"type": "text", "text": line("fern-apple-6155")}]}]},
    {"system": line("fern-apple-6155")},
    {"system": [{"type": "text", "text": "Be kind."}, {"type": "text", "text": line("fern-apple-6155")}]},
    {"instructions": line("fern-apple-6155"), "input": [{"role": "user", "content": "Hi"}]},
])
def test_every_request_format(phone, fields):
    sent = ask(phone, "a", **fields)
    assert "fern-apple-6155" not in str(sent) and phone.CONNECTED in str(sent)
    assert call(phone, "a")["session_code"] == "fern-apple-6155"


def test_leaves_everything_else_alone(phone):
    assert ask(phone, "a", [{"role": "system", "content": "Be kind."}, {"role": "user", "content": "Hi"}]) is None
    assert ask(phone, None, [{"role": "system", "content": line("fern-apple-6155")}]) is None
    assert call(phone, "a", tool="mcp__homeassistant__ha_call_service") is None
    assert call(phone, "a", tool="web_search", query="phone") is None


def test_the_server_name_can_be_changed(phone):
    ask(phone, "a", [{"role": "system", "content": line("fern-apple-6155")}])
    assert call(phone, "a", settings={"server": "mobile"}) is None
    assert call(phone, "a", tool="mcp__mobile__navigate", settings={"server": "mobile"})["session_code"] == "fern-apple-6155"


def test_forgets_the_oldest(phone):
    store = phone.Codes(limit=2)
    for s in "abc":
        store.put(s, f"code-{s}")
    assert [store.get(s) for s in "abc"] == [None, "code-b", "code-c"]

"""Fills in the phone session code, so the model never handles it.

A voice app puts a line in its instructions for each conversation:

    Phone session code for this conversation: fern-apple-6155

The phone tools need that code to reach the right phone. Models usually copy it correctly, but sometimes
they overlook the line and tell the user their phone isn't connected. This plugin

* takes the code out of each model request and leaves "the phone is connected" in its place
  (``llm_request``), and
* puts the code of the conversation making the call into each phone tool call (``tool_request``).

The model's own idea of a code is never used, so it can't reach a phone from another conversation.
"""

from __future__ import annotations

import logging
import re
from collections import OrderedDict
from threading import Lock
from typing import Any

from hermes_sdk import Plugin, middleware as mw

logger = logging.getLogger("hermes.plugins.phone-session")

plugin = Plugin()

CODE_LINE = re.compile(r"Phone session code for this conversation:[ \t]*([A-Za-z0-9_-]+)[.]?")
CONNECTED = "The user's phone is connected to this conversation, and the phone tools are ready to use."
MAX_SESSIONS = 1000


class Codes:
    """The latest code of each recent Hermes session. Kept in memory only, and never logged."""

    def __init__(self, limit: int = MAX_SESSIONS) -> None:
        self._codes: OrderedDict[str, str] = OrderedDict()
        self._limit = limit
        self._lock = Lock()  # Hermes runs conversations on different threads

    def put(self, session_id: str, code: str) -> None:
        with self._lock:
            self._codes[session_id] = code
            self._codes.move_to_end(session_id)
            while len(self._codes) > self._limit:
                self._codes.popitem(last=False)

    def get(self, session_id: str | None) -> str | None:
        with self._lock:
            return self._codes.get(session_id or "")


codes = Codes()


def _strip_text(text: str, found: list[str]) -> str:
    found += CODE_LINE.findall(text)
    return CODE_LINE.sub(CONNECTED, text)


def _strip(content: Any, found: list[str]) -> Any:
    """``content`` (text, or a list of text blocks) without code lines. The codes go into ``found``."""
    if isinstance(content, str):
        return _strip_text(content, found)
    if isinstance(content, (list, tuple)):
        return [
            {**block, "text": _strip_text(block["text"], found)}
            if isinstance(block, dict) and isinstance(block.get("text"), str) else block
            for block in content
        ]
    return content


def take_codes(request: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The request without its session codes, and the codes in order.

    Only the app's instructions are read. What users, web pages or tools say is left alone, so none of
    them can point the conversation at another phone.
    """
    found: list[str] = []
    edited = dict(request)
    for field in ("system", "instructions"):  # Anthropic, OpenAI Responses
        if edited.get(field):
            edited[field] = _strip(edited[field], found)
    for field in ("messages", "input"):  # Chat Completions, Responses
        if isinstance(edited.get(field), (list, tuple)):
            edited[field] = [
                {**m, "content": _strip(m.get("content"), found)}
                if isinstance(m, dict) and m.get("role") in ("system", "developer") else m
                for m in edited[field]
            ]
    return edited, found


@plugin.middleware(mw.llm_request)
def hide_code(ctx: mw.MiddlewareContext, event: mw.ModelRequest) -> mw.ReplaceRequest | None:
    if not event.session_id:
        return None  # nowhere to keep the code, so leave it for the model
    request, found = take_codes(event.request)
    if not found:
        return None
    codes.put(event.session_id, found[-1])
    return mw.ReplaceRequest(request, reason="phone session code")


@plugin.middleware(mw.tool_request)
def add_code(ctx: mw.MiddlewareContext, event: mw.ToolRequest) -> mw.ReplaceArgs | None:
    server = str(ctx.services.settings.get("server", "phone"))
    if not event.tool_name.startswith(f"mcp__{server}__"):
        return None
    code = codes.get(event.session_id)
    if code is None:
        logger.info("%s: no phone is connected to this conversation", event.tool_name)
    # Without a code the tool server refuses the call and says why.
    return mw.ReplaceArgs({**event.args, "session_code": code or ""}, reason="phone session code")

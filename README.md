# hermes-phone-session

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin for voice assistants that control the
user's phone. It connects each phone tool call to the phone the conversation is on, so the model never has
to handle a session code.

## Why

A tool server that serves several phones needs to know which one a call is for. A simple way is a session
code: the phone app makes up a new one for each conversation, tells the tool server, and puts it in the
conversation's instructions:

```
Phone session code for this conversation: fern-apple-6155
```

The model then copies the code into every call. That mostly works, but models sometimes overlook the line and
tell the user their phone isn't connected. Clearer prompts didn't fix that for us, so this plugin does the
copying.

## What it does

- **Before each model request** (`llm_request`), it takes the code out of the instructions and leaves "The
  user's phone is connected to this conversation, and the phone tools are ready to use."
- **Before each phone tool call** (`tool_request`), it sets `session_code` to the code of the conversation
  making the call.

A code the model supplies is always replaced, so one conversation can't reach another's phone. Codes are only
read from the app's instructions (system and developer messages), never from what users, web pages or tools
say. They are kept in memory, for the 1,000 most recent sessions, and never logged.

If a conversation has no code, `session_code` is sent empty. Your tool server should refuse that call.

## What you need

- Hermes Agent with the Python plugin SDK (`hermes_sdk`).
- A client that puts the line above in the system message of its requests.
- An MCP server for the phone, named `phone` in Hermes, whose tools take a `session_code` argument. Make it
  **optional** in the tool's schema: Hermes checks required arguments before plugins can fill them in.

## Install

Put the plugin in your profile's `plugins` folder and enable it:

```bash
git clone https://github.com/winoiknow/hermes-phone-session ~/.hermes/profiles/<profile>/plugins/phone-session
hermes -p <profile> plugins enable phone-session
```

For the default profile, use `~/.hermes/plugins/phone-session` and leave out `-p <profile>`. Then reload the
gateway.

In your agent's instructions, don't mention codes. This works well:

> The conversation's phone is found for you, so leave `session_code` out. If the phone isn't connected, the
> tool's result says so; never say it isn't without having tried.

If your MCP server isn't called `phone`, set its name in the profile's `config.yaml`:

```yaml
plugins:
  entries:
    phone-session:
      settings:
        server: my-phone-server
```

## Tests

Run them with Hermes' own Python, with `hermes_sdk` importable:

```bash
cd tests
PYTHONPATH=~/.hermes/hermes-agent ~/.hermes/hermes-agent/venv/bin/python -m pytest -q
```

## License

MIT

# Chitram MCP server

Local stdio server, standard library only, newline-delimited JSON-RPC.

The configs below use paths relative to the repo, so a clone works without `/workspace/chitram`.
Start Codex, and any client that does not set the working directory, from the repo root.

Start from the repo root: `python3 mcp/server.py`

- Claude Code: the repo root `.mcp.json` uses `${CLAUDE_PROJECT_DIR:-.}/mcp/server.py`. `mcp/claude-code.mcp.json` is the same config.
- OpenCode: the repository root `opencode.json` already registers the server, and `mcp/opencode.json` is an identical copy. Start OpenCode in the repository root or any subdirectory and run `opencode mcp list`. It finds the server by looking in the current directory and its parents. If you already have an `opencode.json`, merge the `chitram` entry into its `mcp` object. The config uses the `mcp.<name>` format, which OpenCode 2 also reads (and normalizes to `mcp.servers`).
  - If a background OpenCode service is already running, check the list again after a moment. `opencode mcp list --standalone` in OpenCode 2.4.6 can report "No MCP servers configured" because it exits before the servers start. An actual `opencode run --standalone` session loads them.
  - OpenCode 2 names the tools `chitram_chitram_*` because it prefixes the server name. In its default Code Mode they appear as `tools.chitram.chitram_*`.
- Codex: copy `mcp/codex.config.toml` to `.codex/config.toml` in the repo. Codex loads that project file only for a trusted project. Start Codex from the repo root so `mcp/server.py` resolves.
- Grok Bot / any MCP client: from the repo root, stdio command `python3 mcp/server.py`.

`GEMINI_API_KEY` should be in the server's environment for transcribe/normalize. The MCP server inherits the environment of the client that starts it. On macOS, if the variable is not set, the MCP server loads the same login Keychain item as the web-app launcher (`CHITRAM_KEYCHAIN_SERVICE`, default `chitram-gemini`) when diagnosing, transcribing, or normalizing. An environment variable takes precedence. The key stays in memory and is never printed or written to config files. If OpenCode's background service was started before you set the environment variable, start OpenCode with `--standalone` from a terminal that has the variable.
On macOS, if Python has no CA bundle, the MCP server also sets SSL_CERT_FILE to certifi's bundle or the system bundle /etc/ssl/cert.pem. HTTPS certificate verification remains enabled.

The server tells clients to read the skill in its `initialize` instructions; the skill is also resource `chitram://skill`, prompt `chitram`, and tool `chitram_get_skill`.
The skill files are also installed for agents at `.agents/skills/chitram/` and `.claude/skills/chitram/`.

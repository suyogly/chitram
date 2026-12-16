# Chitram MCP server

Local stdio server, standard library only, newline-delimited JSON-RPC.

Start: `python3 /workspace/chitram/mcp/server.py`

- Claude Code: copy `.mcp.json` (repo root) or `mcp/claude-code.mcp.json`, or run
  `claude mcp add chitram -- python3 /workspace/chitram/mcp/server.py`
- OpenCode: merge `mcp/opencode.json` into `opencode.json`.
- Codex: add `mcp/codex.config.toml` to `~/.codex/config.toml`.
- Grok Bot / any MCP client: stdio command `python3 /workspace/chitram/mcp/server.py`.

Replace `/workspace/chitram` with the checkout path on another machine.
`GEMINI_API_KEY` must be in the server's environment for transcribe/normalize. Never put the key in these files.
The server tells clients to read the skill in its `initialize` instructions; the skill is also resource `chitram://skill`, prompt `chitram`, and tool `chitram_get_skill`.
The skill files are also installed for agents at `.agents/skills/chitram/` and `.claude/skills/chitram/`.

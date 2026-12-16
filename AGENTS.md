# Chitram agent instructions

Read [skills/chitram/SKILL.md](skills/chitram/SKILL.md) before editing any video or calling a chitram MCP tool.
It holds the exact pipeline steps, the locked caption style, the approved pause and retake rules, past mistakes and edge cases.

- Do not modify `pipeline/original/`. It is the exact approved processing code.
- Never commit API keys. `GEMINI_API_KEY` comes from the environment.
- Never modify a user's original video; jobs work on a copy.

#!/usr/bin/env python3
"""Chitram local MCP server (stdio, newline-delimited JSON-RPC). Standard library only.

Wraps the exact approved pipeline scripts. Read skills/chitram/SKILL.md before using the tools
(also exposed as MCP resource chitram://skill and MCP prompt "chitram").
"""
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from chitram import config, pipeline  # noqa: E402

JOB = {"type": "string", "description": "Job id returned by chitram_create_job (or an absolute job directory path)."}
TENANT = {"type": "string", "description": "Tenant id. Default 'local'. Jobs are stored under <jobs root>/<tenant>/<job>.", "default": "local"}

TOOLS = [
    {"name": "chitram_doctor", "description": "Check ffmpeg, the cut Python (numpy + faster-whisper Silero VAD), the Gemini key presence (never prints it), HyperFrames and namespace support.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "chitram_get_skill", "description": "Return the full Chitram SKILL.md: pipeline steps, locked caption style, pause/retake rules, mistakes made and edge cases. Read it first.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "chitram_create_job", "description": "Create a job from a local video. Copies the source into the job folder; the original is never modified.",
     "inputSchema": {"type": "object", "properties": {"source": {"type": "string", "description": "Absolute path to the source video."}, "job_id": {"type": "string"}, "tenant": TENANT}, "required": ["source"]}},
    {"name": "chitram_list_jobs", "description": "List jobs of a tenant.", "inputSchema": {"type": "object", "properties": {"tenant": TENANT}}},
    {"name": "chitram_job_status", "description": "Show job state and produced files.", "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT}, "required": ["job"]}},
    {"name": "chitram_transcribe", "description": "Step 1: extract mono 16 kHz WAV (sample timeline) and transcribe with Gemini Transcribe 1 via the Interactions API (/v1beta/interactions), verbatim, word timestamps. Do not switch models.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "audio_path": {"type": "string", "description": "Optional pre-extracted audio to send instead."}}, "required": ["job"]}},
    {"name": "chitram_normalize", "description": "Step 2: Gemini 3.5 Flash Lite normalization of the transcript into romanized Latin Nepali and Devanagari+English, strict 1-to-1, '.' and '।' stripped. Writes *_model.json and copies it to *_corrected.json.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "transcript": {"type": "string"}}, "required": ["job"]}},
    {"name": "chitram_apply_corrections", "description": "Step 2b (audit): apply reviewed word corrections, e.g. 'bhidiyo'->'video', 'i'->'I'. corrections = {romanized: [{index, after, reason}], devanagari: [...]} or a path to such JSON.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "corrections": {"description": "Object or path."}}, "required": ["job", "corrections"]}},
    {"name": "chitram_analyze_cut", "description": "Step 3a: run cut_video.py without decisions. Detects the audio/video offset, builds the Silero (min silence 250 ms) + RMS speech map, repairs word ends, proposes retake candidates. Writes nothing to the video.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "transcript": {"type": "string"}, "romanized": {"type": "string"}, "devanagari": {"type": "string"}}, "required": ["job"]}},
    {"name": "chitram_set_cut_decisions", "description": "Step 3b: save decisions.json after reviewing retake candidates in context: remove_retakes [{words:[first,last], label, reason}], kept_repeats [...], protected_pauses [{start,end,reason}], flags.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "decisions": {"description": "Decisions object, JSON string, or path."}}, "required": ["job", "decisions"]}},
    {"name": "chitram_apply_cut", "description": "Step 3c: apply decisions and render the cut with the approved v2 rule: shorten only silences longer than 1.5 s, keep 0.5 s air (about 0.40 s after + 0.10 s before); retakes removed tightly, last clean take kept.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "decisions": {"description": "Optional decisions object or path (otherwise job decisions.json)."}, "render": {"type": "boolean", "default": True}, "transcript": {"type": "string"}, "romanized": {"type": "string"}, "devanagari": {"type": "string"}}, "required": ["job"]}},
    {"name": "chitram_build_captions", "description": "Step 4: remap captions onto the cut timeline (drop removed retake words, clip word ends to speech, rebalance groups) and write HyperFrames projects captions-romanized/ and captions-devanagari/ with the locked style.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "romanized": {"type": "string"}, "devanagari": {"type": "string"}, "cut_video": {"type": "string"}}, "required": ["job"]}},
    {"name": "chitram_render_captions", "description": "Step 5: render both caption projects with HyperFrames 0.10.46 to renders/<name>_captions_<version>.mp4 and report audio stream and loudness.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT, "versions": {"type": "array", "items": {"type": "string", "enum": ["romanized", "devanagari"]}}}, "required": ["job"]}},
    {"name": "chitram_verify", "description": "Step 6: check source untouched, audio streams present and audible, removed retake words absent from captions, no '.' or '।', and return the pause log.",
     "inputSchema": {"type": "object", "properties": {"job": JOB, "tenant": TENANT}, "required": ["job"]}},
    {"name": "chitram_probe_audio", "description": "Check that a video file has an audio stream and measure mean/peak volume, plus container atom layout (edit lists, faststart).",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
]

HANDLERS = {
    "chitram_doctor": lambda a: pipeline.doctor(),
    "chitram_get_skill": lambda a: {"skill": open(config.SKILL_FILE, encoding="utf-8").read()},
    "chitram_create_job": lambda a: pipeline.create_job(a["source"], a.get("job_id"), a.get("tenant", "local")),
    "chitram_list_jobs": lambda a: pipeline.list_jobs(a.get("tenant", "local")),
    "chitram_job_status": lambda a: pipeline.job_status(a["job"], a.get("tenant", "local")),
    "chitram_transcribe": lambda a: pipeline.transcribe(a["job"], a.get("tenant", "local"), a.get("audio_path")),
    "chitram_normalize": lambda a: pipeline.normalize(a["job"], a.get("tenant", "local"), a.get("transcript")),
    "chitram_apply_corrections": lambda a: pipeline.apply_corrections(a["job"], a["corrections"], a.get("tenant", "local")),
    "chitram_analyze_cut": lambda a: pipeline.analyze_cut(a["job"], a.get("tenant", "local"), a.get("transcript"), a.get("romanized"), a.get("devanagari")),
    "chitram_set_cut_decisions": lambda a: pipeline.set_cut_decisions(a["job"], a["decisions"], a.get("tenant", "local")),
    "chitram_apply_cut": lambda a: pipeline.apply_cut(a["job"], a.get("tenant", "local"), a.get("decisions"), a.get("render", True), a.get("transcript"), a.get("romanized"), a.get("devanagari")),
    "chitram_build_captions": lambda a: pipeline.build_captions(a["job"], a.get("tenant", "local"), a.get("romanized"), a.get("devanagari"), a.get("cut_video")),
    "chitram_render_captions": lambda a: pipeline.render_captions(a["job"], a.get("tenant", "local"), a.get("versions")),
    "chitram_verify": lambda a: pipeline.verify(a["job"], a.get("tenant", "local")),
    "chitram_probe_audio": lambda a: pipeline.probe_audio(a["path"]),
}

INSTRUCTIONS = ("Chitram: automatic cuts + Nepali/English captions. Before calling tools, read the skill: "
                "resources/read chitram://skill, the chitram_get_skill tool, or prompts/get 'chitram'. "
                "Order: create_job -> transcribe -> normalize -> (audit corrections) -> analyze_cut -> review retakes -> "
                "set_cut_decisions -> apply_cut -> build_captions -> render_captions -> verify.")


def skill_text():
    return open(config.SKILL_FILE, encoding="utf-8").read()


def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def result(mid, res):
    send({"jsonrpc": "2.0", "id": mid, "result": res})


def error(mid, code, message):
    send({"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}})


def handle(req):
    mid, method = req.get("id"), req.get("method")
    params = req.get("params") or {}
    if method == "initialize":
        return result(mid, {"protocolVersion": params.get("protocolVersion", "2024-11-05"),
                            "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}, "prompts": {"listChanged": False}},
                            "serverInfo": {"name": "chitram", "version": "0.1.0"}, "instructions": INSTRUCTIONS})
    if method in ("notifications/initialized", "notifications/cancelled") or (mid is None and method and method.startswith("notifications/")):
        return
    if method == "ping":
        return result(mid, {})
    if method == "tools/list":
        return result(mid, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if name not in HANDLERS:
            return error(mid, -32602, "unknown tool: %s" % name)
        try:
            res = HANDLERS[name](params.get("arguments") or {})
            return result(mid, {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}]})
        except Exception as e:
            tb = traceback.format_exc()[-2000:]
            return result(mid, {"isError": True, "content": [{"type": "text", "text": "%s: %s\n%s" % (type(e).__name__, e, tb)}]})
    if method == "resources/list":
        return result(mid, {"resources": [{"uri": "chitram://skill", "name": "chitram-skill", "title": "Chitram SKILL.md",
                                           "description": "Full pipeline instructions, rules, mistakes and edge cases.", "mimeType": "text/markdown"}]})
    if method == "resources/read":
        if params.get("uri") == "chitram://skill":
            return result(mid, {"contents": [{"uri": "chitram://skill", "mimeType": "text/markdown", "text": skill_text()}]})
        return error(mid, -32602, "unknown resource")
    if method == "resources/templates/list":
        return result(mid, {"resourceTemplates": []})
    if method == "prompts/list":
        return result(mid, {"prompts": [{"name": "chitram", "description": "Chitram editing instructions (SKILL.md)."}]})
    if method == "prompts/get":
        if params.get("name") == "chitram":
            return result(mid, {"description": "Chitram editing instructions", "messages": [{"role": "user", "content": {"type": "text", "text": skill_text()}}]})
        return error(mid, -32602, "unknown prompt")
    if mid is not None:
        return error(mid, -32601, "method not found: %s" % method)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            error(None, -32700, "parse error")
            continue
        try:
            handle(req)
        except Exception as e:
            if req.get("id") is not None:
                error(req.get("id"), -32603, "internal error: %s" % e)


if __name__ == "__main__":
    main()

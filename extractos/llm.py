"""Gemini adapter for extractos.repair (stdlib only). Key from GEMINI_API_KEY or GEMINI_API_KEY_FILE.

Cost guard: a hard cap on calls per process (LLM_MAX_CALLS, default 30). Only one failing row's text is sent."""
import json
import os
import urllib.request

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_CALLS = int(os.environ.get("LLM_MAX_CALLS", "30"))
_calls = 0


def _key():
    k = os.environ.get("GEMINI_API_KEY")
    if not k and os.environ.get("GEMINI_API_KEY_FILE"):
        k = open(os.environ["GEMINI_API_KEY_FILE"]).read().strip()
    if not k:
        raise RuntimeError("falta GEMINI_API_KEY o GEMINI_API_KEY_FILE")
    return k


def gemini_ask(prompt: str) -> str:
    global _calls
    if _calls >= MAX_CALLS:
        raise RuntimeError("tope de llamadas al LLM alcanzado")
    _calls += 1
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent", body,
        {"Content-Type": "application/json", "x-goog-api-key": _key()})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    return d["candidates"][0]["content"]["parts"][0]["text"]

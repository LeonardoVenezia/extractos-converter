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


def gemini_ask_partes(partes) -> str:
    """Igual que gemini_ask pero con partes mixtas (texto + imagenes en base64), para el respaldo por vision."""
    import urllib.request
    global _calls
    if _calls >= MAX_CALLS:
        raise RuntimeError("tope de llamadas al LLM alcanzado")
    _calls += 1
    parts = []
    for p in partes:
        if isinstance(p, dict) and "image" in p:
            parts.append({"inline_data": {"mime_type": "image/png", "data": p["image"]}})
        elif isinstance(p, dict) and "text" in p:
            parts.append({"text": p["text"]})
        else:
            parts.append({"text": str(p)})
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent", body,
        {"Content-Type": "application/json", "x-goog-api-key": _key()})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.load(r)
    return d["candidates"][0]["content"]["parts"][0]["text"]


def gemini_ask(prompt: str) -> str:
    return gemini_ask_meta(prompt)[0]


def gemini_ask_meta(prompt: str):
    """(texto, {"in": tokens de entrada, "out": tokens de salida}). El uso es lo que se factura."""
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
    u = d.get("usageMetadata") or {}
    uso = {"in": u.get("promptTokenCount", 0), "out": u.get("candidatesTokenCount", 0)}
    return d["candidates"][0]["content"]["parts"][0]["text"], uso

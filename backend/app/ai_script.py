"""Narration written by an OpenAI-compatible LLM for AI-mode videos (Festix IA).

It only improves the phrases that carry no facts (cover intro, one line per photo, closing). Everything that states a date,
a countdown, a place, the program or the dress code always comes from the template script, so the model can't invent data.
Any failure (no AI_* variables, network, bad JSON, a phrase that breaks the rules) falls back to the template, phrase by phrase.
The key is read from the environment and never logged.
"""
import json
import re
import urllib.request

from . import settings

MAX_LINE = 140
TIMEOUT = 20
_MONTHS = r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
_DAYS = r"lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo"
_FACTS = re.compile(rf"\d|\b(?:{_MONTHS}|{_DAYS})\b|https?:|@", re.I)
FREE_KEYS = ("cover", "photo", "closing")


def configured() -> bool:
    return bool(settings.AI_API_KEY and settings.AI_BASE_URL and settings.AI_MODEL)


def _chat(messages: list) -> str:
    body = json.dumps({"model": settings.AI_MODEL, "messages": messages, "temperature": 0.7, "max_tokens": 700}).encode()
    req = urllib.request.Request(f"{settings.AI_BASE_URL}/chat/completions", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {settings.AI_API_KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def _json_of(text: str):
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else None


def _ok_line(s, name: str = "") -> bool:
    """A phrase is usable if it's short plain text without digits, dates, links or day/month names."""
    return isinstance(s, str) and 0 < len(s.strip()) <= MAX_LINE and not _FACTS.search(s)


def validate(raw, base: dict, name: str, spoken_date: str) -> dict:
    """Merges the model's output into `base` (the template script). Invalid phrases keep the template version."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in base.items()}
    if not isinstance(raw, dict):
        return out
    cover = raw.get("cover")
    if base.get("cover") and isinstance(cover, str) and 0 < len(cover.strip()) <= MAX_LINE:
        c = cover.strip()
        # the cover names the event and says the date: it must keep both exactly as the template does, and add nothing factual
        rest = c.replace(name, " ") if name else c
        rest = rest.replace(spoken_date, " ") if spoken_date else rest
        if (not name or name in c) and (not spoken_date or spoken_date in c) and not _FACTS.search(rest):
            out["cover"] = c
    photos = raw.get("photo")
    if isinstance(photos, list):
        for i in range(len(out.get("photo") or [])):
            if i < len(photos) and _ok_line(photos[i]):
                out["photo"][i] = photos[i].strip()
    closing = raw.get("closing")
    if base.get("closing") and _ok_line(closing):
        out["closing"] = closing.strip()
    return out


def improve(base: dict, facts: dict) -> dict:
    """Template script -> script written by the LLM when configured; always returns a valid script."""
    if not configured():
        return base
    n = len(base.get("photo") or [])
    system = ("Eres quien narra, en español neutro y con calidez, el video de una invitación a un evento. Respondes SOLO un objeto JSON "
              'con las claves "cover" (texto), "photo" (lista de textos) y "closing" (texto). Cada frase tiene a lo sumo '
              f"{MAX_LINE} caracteres, es corta y se lee en voz alta. No escribas números con cifras, fechas, lugares ni enlaces, "
              "y no inventes nombres ni datos: usa solo los que se te dan. La frase de portada debe incluir tal cual el nombre y la fecha dados "
              "(si los hay). Las frases de las fotos hablan de recuerdos y emoción, sin describir lo que se ve en ellas.")
    user = json.dumps({"tipo_de_evento": facts.get("kind_label", ""), "tono": facts.get("tone", ""), "nombre": facts.get("name", ""),
                       "fecha_hablada": facts.get("spoken_date", ""), "cantidad_de_fotos": n,
                       "frase_base_portada": base.get("cover", ""), "frase_base_cierre": base.get("closing", "")}, ensure_ascii=False)
    try:
        raw = _json_of(_chat([{"role": "system", "content": system}, {"role": "user", "content": user}]))
    except Exception as e:  # noqa: BLE001 - the template always works
        print(f"[ai_script] sin guion IA: {type(e).__name__}", flush=True)
        return base
    return validate(raw, base, facts.get("name", ""), facts.get("spoken_date", ""))

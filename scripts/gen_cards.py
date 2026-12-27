"""Generate web/plantillas/<key>.json for every greeting card in app/cards.py. Run from backend/: python ../scripts/gen_cards.py"""
import copy, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import cards

base = json.loads((ROOT / "web/plantillas/blanco.json").read_text(encoding="utf-8"))
PHOTO = {"brindis": ("/assets/fotos/brindis.jpg", "Brindis"), "confeti": ("/assets/fotos/confeti.jpg", "Confeti"),
         "globos": ("/assets/fotos/globos.jpg", "Globos"), "pastel": ("/assets/fotos/pastel.jpg", "Pastel")}
for (key, label, cat, tier, preset, pri, sec, bg, icon, parts, title, msg, sig, photo, cd, font) in cards.CARDS:
    c = copy.deepcopy(base)
    c["meta"].update(title=title, description="Toca para abrir tu tarjeta.", image=PHOTO.get(photo, ("/assets/fotos/confeti.jpg",))[0])
    c["opening"]["seal"] = {"type": "icon", "icon": icon, "text": ""}
    c["opening"]["hint"] = "Toca para abrir"
    c["opening"]["confetti"] = parts == "confetti"
    c["theme"] = {"preset": preset, "primary": pri, "secondary": sec, "bg": bg, "fontTitle": font, "particles": parts}
    s = c["sections"]
    s["header"].update(title=title, greeting="Hola", pretitle="", names="")
    s["message"]["text"] = msg
    s["closing"].update(text="", signature=sig)
    for k in ("rsvp", "calendar", "location", "gallery", "itinerary", "dresscode"):
        if k in s: s[k]["enabled"] = False
    if "countdown" in s: s["countdown"]["enabled"] = cd
    if photo in PHOTO:
        s["media"].update(enabled=True, kind="image"); s["media"]["image"].update(src=PHOTO[photo][0], alt=PHOTO[photo][1])
    else:
        s["media"]["enabled"] = False
    (ROOT / "web/plantillas" / f"{key}.json").write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
print(len(cards.CARDS), "tarjetas")

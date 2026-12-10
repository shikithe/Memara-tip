"""Read football identity from the analyst's exact published selection.
No bookmaker lookup, guessing or rewriting of ticket selections.
"""
import re
import unicodedata

ALIASES = {
    "tottenham hotspur": "tottenham", "pec zwolle": "zwolle",
    "rb leipzig": "leipzig", "bayern munich": "bayern munchen", "bayern": "bayern munchen",
    "m gladbach": "borussia monchengladbach", "monchengladbach": "borussia monchengladbach",
    "dresden": "dynamo dresden", "hertha": "hertha berlin", "cologne": "koln",
    "man city": "manchester city", "man united": "manchester united",
    "man utd": "manchester united", "manchester utd": "manchester united",
    "nott m forest": "nottingham forest", "nottm forest": "nottingham forest",
    "real sociedad san sebastian": "real sociedad",
    "viking stavanger": "viking", "feyenoord rotterdam": "feyenoord",
    "sabah baku": "sabah",
    "internazionale": "inter", "inter milan": "inter",
    "red bull salzburg": "salzburg", "rb salzburg": "salzburg",
    "sparta praha": "sparta prague",
}

def norm(value):
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\b(football club|fc|cf|sc|afc|sv|fk|ac|as|calcio|vfb|vfl)\b", " ", text)
    name = " ".join(re.findall(r"[a-z0-9]+", text))
    return ALIASES.get(name, name)

def identity(match):
    if match.get("sport") == "basketball":
        return match.get("home"), match.get("away"), None, None
    fixture = str(match.get("fixture_id") or "")
    parsed = re.fullmatch(r"espn:football:([a-z0-9.]+):(\d+)", fixture)
    league, event_id = (parsed.group(1), parsed.group(2)) if parsed else (None, None)
    home, away = match.get("home"), match.get("away")
    if not home or not away:
        name = match.get("match")
        if isinstance(name, str) and name.count(" - ") == 1:
            h, a = name.split(" - ", 1)
            home, away = home or h.strip(), away or a.strip()
    return home, away, league, event_id

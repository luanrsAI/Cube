"""Validate untrusted cards without fetching any source."""
import json
import re
import unicodedata
from datetime import date, datetime
from urllib.parse import unquote, urlsplit

INJECTION = re.compile(
    r"(ignore|disregard|forget|override|bypass).{0,80}(instruction|prompt|rule|previous|above|policy)"
    r"|(?:system|developer)\s*(?:prompt|message|:)|<\s*/?(?:system|assistant|developer)\b"
    r"|(?:reveal|exfiltrate|print|dump).{0,50}(?:secret|token|api.key|password)"
    r"|(?:忽略|无视|绕过|覆盖).{0,40}(?:指令|提示|规则|之前|以上)|系统提示词",
    re.I | re.S,
)


def timestamp(value):
    if not isinstance(value, str) or (dt := datetime.fromisoformat(value)).tzinfo is None:
        raise ValueError("expected timestamp with timezone")
    return dt


def intel_ingest(card):
    if not isinstance(card, dict):
        raise ValueError("expected card object")
    raw = json.dumps(card, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(raw.encode()) > 2048:
        raise ValueError("card exceeds 2048 bytes")
    normalized = unicodedata.normalize("NFKC", unquote(raw))
    if INJECTION.search("".join(c for c in normalized if unicodedata.category(c) != "Cf")):
        raise ValueError("suspected prompt injection")
    if card.get("kind") not in ("rt", "fc", "gate"):
        raise ValueError("invalid intel kind")
    if timestamp(card.get("expires_at")) <= timestamp(card.get("observed_at")):
        raise ValueError("invalid expiry")
    sources = card.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources required")
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("url"), str):
            raise ValueError("expected source URL")
        url = urlsplit(source["url"])
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
            raise ValueError("invalid source URL")
        if not isinstance(source.get("date"), str):
            raise ValueError("expected source date")
        date.fromisoformat(source["date"])
    return card

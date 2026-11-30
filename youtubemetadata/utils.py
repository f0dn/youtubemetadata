import re
from urllib.parse import parse_qs, urlparse


def extract_playlist_id(url: str) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "list" in qs:
        return qs["list"][0]
    for p in parsed.path.split("/"):
        if p.startswith(("PL", "OLAK", "RDAM")):
            return p
    raise ValueError(f"Could not extract playlist ID from: {url}")


def extract_video_id(url: str) -> str | None:
    """Extract a YouTube video id from watch / youtu.be / shorts / embed urls."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if qs.get("v", [None])[0]:
        return qs["v"][0]
    parts = [p for p in parsed.path.split("/") if p]
    if parsed.netloc == "youtu.be" and parts:
        return parts[0]
    if len(parts) >= 2 and parts[0] in ("shorts", "embed", "v"):
        return parts[1]
    if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{11}", parts[0]):
        return parts[0]
    return None

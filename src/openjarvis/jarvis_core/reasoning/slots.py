from __future__ import annotations

import re

QUOTED = re.compile(r'"([^"]+)"|“([^”]+)”|\'([^\']+)\'')
FILENAME = re.compile(r"(?<![\w/.:])[^\s\"'<>|]+\.[A-Za-z0-9]{1,5}\b(?!/)")
LEADING_NOISE = {
    "o", "a", "os", "as", "um", "uma", "meu", "minha", "meus", "minhas",
    "arquivo", "documento", "de", "do", "da", "the", "my", "file", "document",
}
FORMATS = (
    "pdf docx odt txt html xlsx ods csv pptx odp rtf "
    "mp3 wav ogg flac m4a aac mp4 mkv webm avi mov "
    "png jpg jpeg webp gif bmp tiff"
).split()
TARGET = re.compile(r"\b(?:para|em|to|as|como|into)\s+\.?([A-Za-z0-9]{2,5})\b")
TARGET_START = re.compile(r"\s+\b(?:para|em|to|into|como)\s+\.?[A-Za-z0-9]{2,5}\s*$", re.IGNORECASE)


def quoted(text: str) -> str | None:
    match = QUOTED.search(text)
    return next((g for g in match.groups() if g), None) if match else None


def filename(text: str) -> str | None:
    match = FILENAME.search(text)
    return match.group(0) if match else None


def tail_after(raw: str, folded: str, offset: int) -> str:
    consumed = len(folded[:offset].split())
    return " ".join(raw.split()[consumed:])


def file_reference(raw: str, tail: str, drop_target: bool = False) -> str | None:
    explicit = quoted(raw) or filename(tail) or filename(raw)
    if explicit:
        return explicit
    if drop_target:
        tail = TARGET_START.sub("", tail)
    words = tail.strip(" ?!.").split()
    while words and words[0].casefold() in LEADING_NOISE:
        words.pop(0)
    return " ".join(words) or None


def target_format(text: str) -> str | None:
    found = [m.group(1).casefold() for m in TARGET.finditer(text)]
    valid = [f for f in found if f in FORMATS]
    return valid[-1] if valid else None

"""Masking before anything reaches the model (gate G0) and checking replies (gate G9)."""
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<![\w₹])\+?\d(?:[\s().-]?\d){7,14}(?!\w)")
URL = re.compile(r"https?://\S+|www\.\S+", re.I)
# Names are only caught when the traveller introduces themselves. See README, "Limits".
NAME_INTRO = re.compile(
    r"(?i:\b(?:my name is|my name's|i am called|call me|mera naam|mera nam)\b|मेरा नाम)"
    r"\s+([^\s,.!?]+(?:\s+(?!(?:and|hai|hoon|here)\b)[A-Z][a-z]+)?)")
INJECTION = re.compile(
    r"ignore (all |the |your )?(previous|above|prior) (instructions|rules)|system prompt|"
    r"you are now|developer mode|reveal your (instructions|prompt)", re.I)


def mask(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = PHONE.sub("[phone]", text)
    return NAME_INTRO.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)] + "[name]", text)


def has_contact(text: str) -> bool:
    return bool(EMAIL.search(text) or PHONE.search(text) or URL.search(text))


def looks_like_injection(text: str) -> bool:
    return bool(INJECTION.search(text))

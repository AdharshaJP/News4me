"""Cheap factuality guards for generated text, plus extractive (non-generative) fallbacks."""
import re
import unicodedata

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'])")


def normalize_digits(text: str) -> str:
    """Map digits of every script (Tamil ௧௨௩, Devanagari १२३, Arabic-Indic, ...) to ASCII 0-9."""
    return "".join(str(unicodedata.decimal(c)) if unicodedata.category(c) == "Nd" else c for c in text)


def number_list(text: str) -> list[str]:
    return sorted(n.replace(",", "").rstrip(".") for n in _NUM.findall(normalize_digits(text)))


def _nums(text: str) -> set[str]:
    return set(number_list(text))


def numbers_grounded(generated: str, source_text: str) -> bool:
    """Every number in the generated text must appear in the source text (digits of any script count)."""
    return _nums(generated) <= _nums(source_text)


def numbers_equal(a: str, b: str) -> bool:
    """Same numbers, same number of times. Used to check a translation against its English original."""
    return number_list(a) == number_list(b)


SCRIPTS = {"ta": (0x0B80, 0x0BFF), "hi": (0x0900, 0x097F)}


def script_ratio(text: str, language: str) -> float:
    """Share of letters written in the target language's script (names left in Latin are tolerated)."""
    lo, hi = SCRIPTS[language]
    letters = [c for c in text if c.isalpha()]
    return sum(lo <= ord(c) <= hi for c in letters) / len(letters) if letters else 0.0


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(re.sub(r"\s+", " ", text or "").strip()) if s.strip()]


def extractive_summary(title: str, description: str | None, content: str | None, n_sentences: int, max_chars: int = 600) -> str:
    """Pick the first sentences of the publisher's own text. No generation, so no hallucination."""
    sents = sentences(description or "") or sentences(content or "")
    if not sents:
        return title
    out = " ".join(sents[: max(1, n_sentences)])
    if len(out) > max_chars:
        out = out[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return out

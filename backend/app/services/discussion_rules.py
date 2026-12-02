"""Pure rules for reader discussions: no database, no I/O."""
import base64
import json
import math
import re
import unicodedata
import uuid
from datetime import datetime, timezone

SORTS = ("relevant", "new", "top")
POST_SORTS = SORTS + ("replied", "active")  # posts can also be ordered by replies and by recent activity
REACTIONS = ("insightful", "helpful", "interesting")
MAX_MENTIONS = 5  # readers named in one post or comment; more is treated as spam
RESERVED_NAMES = {"admin", "administrator", "moderator", "mod", "mods", "news4me", "staff", "editor", "editors", "support", "system",
                  "anonymous", "deleted", "newsdesk", "official"}
NAME_PUNCT = " ._-'"
# Characters that can make text read in a different order than it was written (used to spoof other people's words)
BIDI_CONTROLS = {"‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩"}


class RuleError(ValueError):
    """A plain-language reason the input was refused. Safe to show to the reader."""


# ---------------------------------------------------------------- names


def validate_display_name(raw: str) -> tuple[str, str]:
    """Returns (display name, unique key). Letters of any script (Tamil and Devanagari included), numbers, and . _ - ' only."""
    name = unicodedata.normalize("NFC", re.sub(r"\s+", " ", (raw or "").strip()))
    if not 3 <= len(name) <= 24:
        raise RuleError("Display names are 3 to 24 characters long.")
    for ch in name:
        if unicodedata.category(ch)[0] not in "LMN" and ch not in NAME_PUNCT:
            raise RuleError("Use letters, numbers, spaces and . _ - ' in a display name.")
    if not any(unicodedata.category(c)[0] == "L" for c in name):
        raise RuleError("Include at least one letter in your display name.")
    if name[0] in NAME_PUNCT or name[-1] in NAME_PUNCT:
        raise RuleError("A display name should start and end with a letter or number.")
    key = unicodedata.normalize("NFKC", name).casefold()
    if key.replace(" ", "").replace(".", "").replace("_", "").replace("-", "") in RESERVED_NAMES:
        raise RuleError("That name is reserved. Please pick another.")
    return name, key


# ---------------------------------------------------------------- text


def clean_text(raw: str, max_len: int, label: str, *, allow_empty: bool = False) -> str:
    """Plain text only: no HTML is ever rendered. Normalises newlines, drops control and direction-spoofing characters,
    and keeps the joiners that Tamil and Hindi need."""
    text = unicodedata.normalize("NFC", raw or "").replace("\r\n", "\n").replace("\r", "\n")
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in BIDI_CONTROLS or cat in ("Cs", "Co", "Cn") or (cat == "Cc" and ch not in "\n\t"):
            continue
        kept.append(ch)
    text = re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip()
    if not text and not allow_empty:
        raise RuleError(f"{label} can't be empty.")
    if len(text) > max_len:
        raise RuleError(f"{label} is too long: {len(text)} characters, and the limit is {max_len}.")
    return text


# ---------------------------------------------------------------- mentions

def _name_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LMN" or ch in NAME_PUNCT  # letters (with Tamil/Hindi vowel signs), numbers, and . _ - '


def mention_candidates(text: str) -> list[list[str]]:
    """For each '@' in the text, the possible names that could follow it, longest first.
    Display names may contain spaces, so '@Asha K and' could mean 'Asha K' or 'Asha'. The caller keeps the longest that is a real reader.
    Returned as case-folded keys, the same form display names are made unique by."""
    out: list[list[str]] = []
    text = text or ""
    for i, ch in enumerate(text):
        if ch != "@" or (i > 0 and (unicodedata.category(text[i - 1])[0] in "LMN" or text[i - 1] in "@_")):
            continue  # an email address or a doubled @ is not a mention
        j = i + 1
        while j < len(text) and j - i <= 24 and _name_char(text[j]):
            j += 1
        words = text[i + 1:j].split(" ")
        options = []
        for n in range(len(words), 0, -1):
            cand = " ".join(w for w in words[:n] if w).strip(NAME_PUNCT)
            if len(cand) >= 3:
                options.append(unicodedata.normalize("NFKC", cand).casefold())
        if options:
            out.append(options)
    return out


# ---------------------------------------------------------------- ranking


def hot(score: int, created: datetime) -> float:
    """'Most relevant': votes blended with recency, in one number that does NOT depend on the current time.
    Every vote counts (even the first one moves an item), and each tenfold change in net votes is worth about 12.5 hours of age. Because it is fixed when the item is created
    or voted on, the order stays the same from one page request to the next, so cursors never skip or repeat items."""
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    sign = (score > 0) - (score < 0)
    return round(sign * math.log10(1 + abs(score)) + (created.timestamp() - 1_700_000_000) / 45000, 7)


# ---------------------------------------------------------------- cursors


def encode_cursor(sort: str, values: list) -> str:
    return base64.urlsafe_b64encode(json.dumps({"s": sort, "v": values}).encode()).decode().rstrip("=")


def decode_cursor(cursor: str, sort: str) -> list:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode())
        if data["s"] != sort or not isinstance(data["v"], list):
            raise ValueError
        return data["v"]
    except (ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        raise RuleError("That page link is no longer valid. Reload the discussion.")


def parse_cursor_values(sort: str, values: list) -> list:
    """Turn the JSON values back into the types the database compares against."""
    try:
        if sort == "new":
            return [datetime.fromisoformat(values[0]), uuid.UUID(values[1])]
        if sort in ("top", "replied"):
            return [int(values[0]), datetime.fromisoformat(values[1]), uuid.UUID(values[2])]
        if sort == "active":
            return [datetime.fromisoformat(values[0]), uuid.UUID(values[1])]
        return [float(values[0]), uuid.UUID(values[1])]
    except (ValueError, TypeError, IndexError):
        raise RuleError("That page link is no longer valid. Reload the discussion.")


def item_status(*, removed: bool, deleted_at, hidden_at) -> str:
    if removed:
        return "removed"
    if deleted_at is not None:
        return "deleted"
    if hidden_at is not None:
        return "hidden"
    return "ok"

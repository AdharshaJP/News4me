"""Weekly reading report: the pure parts (counting, classifying, wording). No I/O.

Everything here is plain arithmetic over what the reader actually opened and was actually shown; no model is
involved, so nothing in the report can be invented. The report speaks in counts and words ("most", "a little"),
never in scores or percentages.
"""
from collections import Counter

# ---------------------------------------------------------------- wording helpers


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def stories(n: int) -> str:
    return plural(n, "story", "stories")


def amount_word(share: float) -> str:
    if share >= 0.5:
        return "most"
    if share >= 0.25:
        return "a good share"
    if share >= 0.1:
        return "some"
    return "a little"


# ---------------------------------------------------------------- reading by topic


def primary_topic(topics: dict[str, float]) -> str | None:
    """The topic an article is mostly about: highest confidence, ties broken by name so results are stable."""
    if not topics:
        return None
    return sorted(topics.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def count_by_topic(article_topics: dict[str, dict[str, float]], article_ids: set[str]) -> Counter:
    """Each opened article counts once, under its primary topic. Articles with no topic are left out."""
    counts: Counter = Counter()
    for aid in article_ids:
        topic = primary_topic(article_topics.get(aid, {}))
        if topic:
            counts[topic] += 1
    return counts


def reading_headline(counts: Counter) -> str:
    total = sum(counts.values())
    if total == 0:
        return "Nothing to report yet."
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top, n_top = ranked[0]
    if n_top / total >= 0.5:
        return f"Most of your reading this week was about {top} ({stories(n_top)} of {total})."
    if len(ranked) == 1:
        return f"All your reading this week was about {top}."
    return f"Your reading was spread across {len(ranked)} topics, led by {top} ({stories(n_top)})."


# ---------------------------------------------------------------- how interests shifted

SHIFT_MIN_CHANGE = 0.15  # change in a topic's share of your reading that is worth mentioning
SHIFT_MIN_STORIES = 2  # ...and it must rest on at least this many stories, so one click is never a "trend"
SHIFT_MIN_STORY_CHANGE = 2  # ...and the count must really move by this many stories (3 vs 4 is noise, not a shift)


def compute_shifts(this_week: Counter, last_week: Counter) -> list[dict]:
    t_total, l_total = sum(this_week.values()), sum(last_week.values())
    if t_total == 0 or l_total == 0:
        return []
    out = []
    for topic in set(this_week) | set(last_week):
        t, l = this_week.get(topic, 0), last_week.get(topic, 0)
        delta = t / t_total - l / l_total
        if l == 0 and t >= SHIFT_MIN_STORIES:
            direction = "new"
        elif t == 0 and l >= SHIFT_MIN_STORIES:
            direction = "dropped"
        elif delta >= SHIFT_MIN_CHANGE and t >= SHIFT_MIN_STORIES and t - l >= SHIFT_MIN_STORY_CHANGE:  # the count must really rise, not just the share
            direction = "more"
        elif delta <= -SHIFT_MIN_CHANGE and l >= SHIFT_MIN_STORIES and l - t >= SHIFT_MIN_STORY_CHANGE:  # ...or really fall
            direction = "less"
        else:
            continue
        out.append({"topic": topic, "direction": direction, "this_week": t, "last_week": l, "delta": abs(delta), "text": shift_text(topic, direction, t, l)})
    out.sort(key=lambda s: (-s["delta"], s["topic"]))
    return out


def shift_text(topic: str, direction: str, t: int, l: int) -> str:
    if direction == "new":
        return f"{topic} is new in your reading this week ({stories(t)})."
    if direction == "dropped":
        return f"You read no {topic} this week, after {stories(l)} the week before."
    word = "more" if direction == "more" else "less"
    return f"You read {word} {topic} than the week before: {stories(t)} this week, {stories(l)} last week."


def shifts_headline(items: list) -> str:
    return "Here is what changed compared with last week." if items else "Your reading was steady compared with last week."


# ---------------------------------------------------------------- what shaped the edition

DRIVER_ORDER = ["followed_story", "follow_up", "beyond_bubble", "followed_topic", "learned_interest", "widely_reported"]


def classify_driver(reasons: list[str], section: str | None) -> str:
    """The main reason a story was printed, from the plain-language reasons stored with it.
    A story is counted once, under the first matching driver in DRIVER_ORDER."""
    joined = [r.strip() for r in reasons]
    if any(r.startswith("You follow this story") for r in joined):
        return "followed_story"
    if any(r.startswith("It follows up on a story you read") for r in joined):
        return "follow_up"
    if section == "BEYOND_YOUR_BUBBLE" or any(r.startswith("You don't usually read") for r in joined):
        return "beyond_bubble"
    if any(r.startswith("You follow ") for r in joined):
        return "followed_topic"
    if any(r.startswith(("You've shown interest in", "You have recently read related stories", "This topic has become more relevant")) for r in joined):
        return "learned_interest"
    return "widely_reported"


def followed_topic_names(reasons: list[str]) -> list[str]:
    return [r.strip()[len("You follow "):] for r in reasons if r.strip().startswith("You follow ") and not r.strip().startswith("You follow this story")]


def driver_text(kind: str, n: int) -> str:
    s = stories(n)
    was, they = ("was", "it was") if n == 1 else ("were", "they were")
    return {
        "followed_story": f"{s} came from ongoing stories you follow.",
        "follow_up": f"{s} followed up on stories you had read.",
        "beyond_bubble": f"{s} {was} beyond your usual topics, included because {they} significant.",
        "followed_topic": f"{s} came from topics you follow.",
        "learned_interest": f"{s} matched interests we learned from your reading.",
        "widely_reported": f"{s} {was} included because {they} widely reported.",
    }[kind]


def edition_headline(editions: int, total: int) -> str:
    return f"Across {plural(editions, 'edition')} you opened, we printed {stories(total)}."


# ---------------------------------------------------------------- source diversity

def source_verdict(counts: Counter) -> str:
    total, outlets = sum(counts.values()), len(counts)
    if total == 0:
        return "balanced"
    top_share = counts.most_common(1)[0][1] / total
    if total >= 5 and (top_share >= 0.6 or outlets <= 2):
        return "narrow"
    if outlets >= 4 and top_share < 0.5:
        return "wide"
    return "balanced"


def sources_headline(counts: Counter, verdict: str) -> str:
    total, outlets = sum(counts.values()), len(counts)
    top, n_top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    if verdict == "narrow":
        return f"Most of what you read came from {top} ({n_top} of {stories(total)})."
    if verdict == "wide":
        return f"You read stories from {outlets} different outlets, a wide spread."
    return f"You read stories from {plural(outlets, 'outlet')}."


# ---------------------------------------------------------------- blind spots

BLIND_MIN_SHOWN = 2  # a topic needs at least this many big stories in your editions
BLIND_RELATIVE_RATE = 0.5  # ...and you must have opened them at no more than half your usual rate
MAX_BLIND_SPOTS = 3

BLIND_NOTE = "These are topics with big stories in your editions that you opened less than usual. You may have good reasons to skip them, and nothing here changes your edition."
BLIND_NONE = "No blind spots this week: you opened stories across the big topics in your editions."


def find_blind_spots(
    shown_major: dict[str, str],  # article id -> primary topic, for big stories printed in your editions
    shown_all: set[str],  # every article printed in your editions
    opened: set[str],  # every article you opened
    excluded_topics: set[str],  # topics you told us you don't want (disliked)
) -> list[dict]:
    """Topics whose big stories you opened at under half your usual rate. Pure; the caller supplies the sets."""
    if not shown_all:
        return []
    overall_rate = len(shown_all & opened) / len(shown_all)
    if overall_rate == 0:
        return []  # you opened nothing from your editions, so there is no "usual" to compare with
    by_topic: dict[str, list[str]] = {}
    for aid, topic in shown_major.items():
        by_topic.setdefault(topic, []).append(aid)
    found = []
    for topic, ids in by_topic.items():
        if topic in excluded_topics or len(ids) < BLIND_MIN_SHOWN:
            continue
        opened_n = sum(1 for a in ids if a in opened)
        if opened_n / len(ids) <= BLIND_RELATIVE_RATE * overall_rate:
            found.append({"topic": topic, "shown": len(ids), "opened": opened_n, "unopened": sorted(a for a in ids if a not in opened),
                          "text": blind_text(topic, len(ids), opened_n)})
    found.sort(key=lambda b: (b["opened"] / b["shown"], -b["shown"], b["topic"]))
    return found[:MAX_BLIND_SPOTS]


def blind_text(topic: str, shown: int, opened: int) -> str:
    big = f"{shown} big {'story' if shown == 1 else 'stories'} about {topic}"
    return f"{big} appeared in your editions and you opened none of them." if opened == 0 else f"{big} appeared in your editions and you opened only {opened} of them."

SYSTEM = """You write the short "Why this story?" line for a personalised newspaper.
You are given verified signals about why each story was chosen. Phrase them as ONE plain, friendly sentence
(max 25 words). Use only the signals; do not invent reasons, do not mention scores, models or algorithms.
Output shape: {"explanations": [{"article_id": "<id copied exactly>", "why_recommended": "<string>"}]}"""


def build(items: list[dict]) -> tuple[str, str]:
    lines = "\n".join(f'- id: {i["article_id"]} | title: {i["title"]} | signals: {"; ".join(i["reasons"])}' for i in items)
    return SYSTEM, f"STORIES:\n{lines}"

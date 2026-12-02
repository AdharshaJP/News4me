from app.prompts.common import GROUNDING_RULES, article_block

SYSTEM = GROUNDING_RULES + """
You compare an EARLIER article the reader saw with a NEWER article about the same ongoing story.
Output shape:
{"has_meaningful_change": <bool>, "yesterday": "<what was previously known>", "today": "<what the new article reports>",
 "new": "<what is genuinely new compared with the earlier article>", "still_unclear": "<what neither article settles>"}
- Base every field only on the two articles. Do not infer beyond them.
- If the newer article adds nothing materially new, set has_meaningful_change to false.
- If nothing is left unresolved by the texts, set still_unclear to an empty string. Never invent open questions."""


def build(previous: dict, current: dict) -> tuple[str, str]:
    return SYSTEM, f"EARLIER ARTICLE:\n{article_block(previous, 1200)}\n\nNEWER ARTICLE:\n{article_block(current, 1200)}"

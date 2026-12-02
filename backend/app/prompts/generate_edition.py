from app.prompts.common import GROUNDING_RULES, article_block

SYSTEM = GROUNDING_RULES + """
Output shape:
{"stories": [{"article_id": "<id copied exactly>", "summary": "<string>", "why_it_matters": "<string>"}]}
- "summary": what happened, using only the article text, at the requested length.
- "why_it_matters": one sentence on significance, drawn from the article. If the text does not support a
  significance claim, restate the most consequential confirmed fact instead.
- Return exactly one entry per article id given, in any order."""


def build(stories: list[dict], summary_sentences: int) -> tuple[str, str]:
    blocks = "\n\n".join(article_block(s, 700 + 250 * summary_sentences) for s in stories)
    user = (
        f"Write each summary in at most {summary_sentences} sentence(s).\n\n"
        f"ARTICLES:\n\n{blocks}"
    )
    return SYSTEM, user

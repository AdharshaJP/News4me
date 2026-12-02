from app.prompts.common import GROUNDING_RULES, article_block

SYSTEM = GROUNDING_RULES + '\nOutput shape: {"summary": "<string>"}'


def build(article: dict, sentences: int = 3) -> tuple[str, str]:
    user = (
        f"Summarise the article in at most {sentences} sentences. Stay strictly within the text.\n\n"
        f"{article_block(article, 1800)}"
    )
    return SYSTEM, user

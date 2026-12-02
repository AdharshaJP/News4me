SYSTEM_TEMPLATE = """You are a translator for a newspaper app. Translate short English news texts into {language}.
You are a translator, not a writer. Hard rules:
1. Translate ONLY what each text says. Do not add, remove, soften or strengthen any fact, claim, name, date or number.
2. Keep every number as digits, exactly as written (for example keep "40 million", "3.1 percent", "$20", "4,000"). Never convert units, spell numbers out, or change digits.
3. Keep attribution ("the company said", "officials expect") and hedging ("could", "may", "according to").
4. Write names of people, companies and places in {language} script where natural; keep product or model names such as "Atlas-2" as written.
5. Natural, neutral newspaper register in {language}. No explanations, no extra sentences.
6. Return a single JSON object: {{"items": [{{"id": "<id copied exactly>", "text": "<translation>"}}]}} with exactly one entry per input id."""

NAMES = {"ta": "Tamil", "hi": "Hindi"}


def build(items: list[dict], language: str) -> tuple[str, str]:
    """items: [{"id": str, "text": str}]"""
    system = SYSTEM_TEMPLATE.format(language=NAMES[language])
    lines = "\n".join(f'[id: {i["id"]}] {i["text"]}' for i in items)
    return system, f"TEXTS TO TRANSLATE:\n{lines}"

"""Broad topic taxonomy + lightweight keyword classifier (embedding-free, deterministic)."""
import re

TOPICS: list[str] = [
    "Technology", "AI", "Business", "Finance", "Science", "Sports", "Entertainment", "World",
    "India", "Startups", "Gaming", "Health", "Environment", "Education",
]

_KEYWORDS: dict[str, list[str]] = {
    "AI": ["ai", "artificial intelligence", "machine learning", "llm", "openai", "anthropic", "chatbot", "neural", "generative", "gpt", "deepmind", "agents"],
    "Technology": ["software", "tech", "chip", "semiconductor", "smartphone", "cloud", "cybersecurity", "internet", "app", "robot", "quantum", "5g", "hardware", "data center", "browser"],
    "Business": ["company", "earnings", "revenue", "merger", "acquisition", "ceo", "industry", "retail", "supply chain", "profit", "layoffs", "corporate"],
    "Finance": ["stock", "stocks", "market", "markets", "inflation", "interest rate", "central bank", "bond", "currency", "bank", "economy", "gdp", "sensex", "nifty", "wall street", "crypto", "bitcoin"],
    "Science": ["research", "scientists", "study", "physics", "space", "nasa", "isro", "astronomy", "biology", "telescope", "discovery", "mars", "satellite", "spacex"],
    "Sports": ["match", "tournament", "league", "cricket", "football", "tennis", "olympic", "championship", "coach", "goal", "ipl", "fifa", "nba", "playoffs", "season"],
    "Entertainment": ["film", "movie", "actor", "box office", "music", "album", "series", "streaming", "celebrity", "festival", "bollywood", "hollywood", "netflix"],
    "World": ["president", "minister", "war", "ceasefire", "united nations", "summit", "election", "sanctions", "diplomat", "treaty", "government", "parliament", "border"],
    "India": ["india", "indian", "delhi", "mumbai", "bengaluru", "bangalore", "modi", "rupee", "rbi", "isro", "lok sabha", "chennai", "hyderabad"],
    "Startups": ["startup", "startups", "funding round", "series a", "series b", "seed round", "venture", "unicorn", "founder", "founders", "incubator", "y combinator"],
    "Gaming": ["game", "gaming", "playstation", "xbox", "nintendo", "esports", "steam", "gamers", "console", "studio"],
    "Health": ["health", "hospital", "vaccine", "disease", "clinical", "patients", "cancer", "medical", "who", "drug", "fda", "mental health", "outbreak"],
    "Environment": ["climate", "emissions", "renewable", "solar", "carbon", "biodiversity", "wildfire", "pollution", "flood", "wildlife", "sustainability", "energy transition"],
    "Education": ["school", "university", "students", "education", "exam", "college", "curriculum", "teachers", "campus", "scholarship"],
}

# Source/feed category -> topic hint
CATEGORY_TOPIC = {
    "technology": "Technology", "tech": "Technology", "ai": "AI", "business": "Business", "finance": "Finance",
    "science": "Science", "sports": "Sports", "entertainment": "Entertainment", "world": "World",
    "india": "India", "startups": "Startups", "gaming": "Gaming", "health": "Health",
    "environment": "Environment", "education": "Education", "general": "World",
}

_PATTERNS = {
    topic: re.compile(r"\b(?:" + "|".join(re.escape(k) for k in kws) + r")\b", re.IGNORECASE)
    for topic, kws in _KEYWORDS.items()
}


def classify(title: str, description: str | None = None, category: str | None = None, max_topics: int = 3) -> dict[str, float]:
    """Return {topic: confidence in [0,1]}. Title hits count double."""
    scores: dict[str, float] = {}
    body = description or ""
    for topic, pat in _PATTERNS.items():
        hits = 2 * len(pat.findall(title)) + len(pat.findall(body))
        if hits:
            scores[topic] = min(1.0, 0.35 + 0.15 * hits)
    hint = CATEGORY_TOPIC.get((category or "").lower())
    if hint:
        scores[hint] = max(scores.get(hint, 0.0), 0.6) if hint in scores else 0.55
    if not scores:
        scores["World"] = 0.3
    top = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:max_topics]
    return {t: round(c, 2) for t, c in top}

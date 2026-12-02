"""Default source configuration. Rows live in the news_sources table and can be edited at runtime."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article import NewsSource

# (name, url, kind, category, priority, country, region, scope)
# scope: global = world wire | national = a local outlet reporting on its own country | regional = one state/city
#        mixed  = based in a country but mostly runs the world wire: its stories are NOT counted as local news
# A country filter shows stories from that country's national/regional outlets only.
DEFAULT_SOURCES = [
    ("BBC News - World", "http://feeds.bbci.co.uk/news/world/rss.xml", "rss", "world", 9, None, None, "global"),
    ("BBC News - Technology", "http://feeds.bbci.co.uk/news/technology/rss.xml", "rss", "technology", 8, None, None, "global"),
    ("BBC News - Business", "http://feeds.bbci.co.uk/news/business/rss.xml", "rss", "business", 8, None, None, "global"),
    ("BBC News - Science", "http://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "rss", "science", 8, None, None, "global"),
    ("BBC News - Health", "http://feeds.bbci.co.uk/news/health/rss.xml", "rss", "health", 8, None, None, "global"),
    ("The Guardian - World", "https://www.theguardian.com/world/rss", "rss", "world", 8, None, None, "global"),
    ("The Guardian - Technology", "https://www.theguardian.com/technology/rss", "rss", "technology", 7, None, None, "global"),
    ("The Hindu - National", "https://www.thehindu.com/news/national/feeder/default.rss", "rss", "india", 8, "IN", None, "national"),
    ("Times of India - Top Stories", "https://timesofindia.indiatimes.com/rssfeedstopstories.cms", "rss", "india", 6, "IN", None, "mixed"),
    ("NPR - News", "https://feeds.npr.org/1001/rss.xml", "rss", "world", 8, None, None, "global"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "rss", "technology", 7, None, None, "global"),
    ("TechCrunch", "https://techcrunch.com/feed/", "rss", "startups", 7, None, None, "global"),
    ("ESPN - Top Headlines", "https://www.espn.com/espn/rss/news", "rss", "sports", 6, None, None, "global"),
    # Local and regional outlets. Every URL here was fetched and parsed before it was added.
    ("The Hindu - Tamil Nadu", "https://www.thehindu.com/news/national/tamil-nadu/feeder/default.rss", "rss", "india", 6, "IN", "tamil-nadu", "regional"),
    ("The Hindu - Karnataka", "https://www.thehindu.com/news/national/karnataka/feeder/default.rss", "rss", "india", 6, "IN", "karnataka", "regional"),
    ("The Hindu - Kerala", "https://www.thehindu.com/news/national/kerala/feeder/default.rss", "rss", "india", 6, "IN", "kerala", "regional"),
    ("The Hindu - Telangana", "https://www.thehindu.com/news/national/telangana/feeder/default.rss", "rss", "india", 6, "IN", "telangana", "regional"),
    ("The Hindu - Andhra Pradesh", "https://www.thehindu.com/news/national/andhra-pradesh/feeder/default.rss", "rss", "india", 6, "IN", "andhra-pradesh", "regional"),
    ("The Hindu - Chennai", "https://www.thehindu.com/news/cities/chennai/feeder/default.rss", "rss", "india", 6, "IN", "tamil-nadu", "regional"),
    ("The Hindu - Bengaluru", "https://www.thehindu.com/news/cities/bangalore/feeder/default.rss", "rss", "india", 6, "IN", "karnataka", "regional"),
    ("The Hindu - Mumbai", "https://www.thehindu.com/news/cities/mumbai/feeder/default.rss", "rss", "india", 6, "IN", "maharashtra", "regional"),
    ("The Hindu - Delhi", "https://www.thehindu.com/news/cities/Delhi/feeder/default.rss", "rss", "india", 6, "IN", "delhi", "regional"),
    ("The Hindu - Hyderabad", "https://www.thehindu.com/news/cities/Hyderabad/feeder/default.rss", "rss", "india", 6, "IN", "telangana", "regional"),
    ("NDTV - Top Stories", "https://feeds.feedburner.com/ndtvnews-top-stories", "rss", "india", 7, "IN", None, "mixed"),
    ("NDTV - India", "https://feeds.feedburner.com/ndtvnews-india-news", "rss", "india", 7, "IN", None, "national"),
    ("Indian Express - India", "https://indianexpress.com/section/india/feed/", "rss", "india", 7, "IN", None, "national"),
    ("Indian Express - Chennai", "https://indianexpress.com/section/cities/chennai/feed/", "rss", "india", 6, "IN", "tamil-nadu", "regional"),
    ("Indian Express - Mumbai", "https://indianexpress.com/section/cities/mumbai/feed/", "rss", "india", 6, "IN", "maharashtra", "regional"),
    ("Indian Express - Delhi", "https://indianexpress.com/section/cities/delhi/feed/", "rss", "india", 6, "IN", "delhi", "regional"),
    ("Indian Express - Bangalore", "https://indianexpress.com/section/cities/bangalore/feed/", "rss", "india", 6, "IN", "karnataka", "regional"),
    ("Hindustan Times - India", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "rss", "india", 7, "IN", None, "national"),
    ("Hindustan Times - Delhi", "https://www.hindustantimes.com/feeds/rss/cities/delhi-news/rssfeed.xml", "rss", "india", 6, "IN", "delhi", "regional"),
    ("Hindustan Times - Mumbai", "https://www.hindustantimes.com/feeds/rss/cities/mumbai-news/rssfeed.xml", "rss", "india", 6, "IN", "maharashtra", "regional"),
    ("Times of India - India", "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms", "rss", "india", 7, "IN", None, "national"),
    ("Times of India - Chennai", "https://timesofindia.indiatimes.com/rssfeeds/2950623.cms", "rss", "india", 6, "IN", "tamil-nadu", "regional"),
    ("Times of India - Bengaluru", "https://timesofindia.indiatimes.com/rssfeeds/-2128833038.cms", "rss", "india", 6, "IN", "karnataka", "regional"),
    ("Times of India - Mumbai", "https://timesofindia.indiatimes.com/rssfeeds/-2128838597.cms", "rss", "india", 6, "IN", "maharashtra", "regional"),
    ("Times of India - Delhi", "https://timesofindia.indiatimes.com/rssfeeds/-2128839596.cms", "rss", "india", 6, "IN", "delhi", "regional"),
    ("Times of India - Hyderabad", "https://timesofindia.indiatimes.com/rssfeeds/-2128816011.cms", "rss", "india", 6, "IN", "telangana", "regional"),
    ("Scroll.in", "https://feeds.feedburner.com/ScrollinArticles.rss", "rss", "india", 7, "IN", None, "national"),
    ("NYT - U.S.", "https://rss.nytimes.com/services/xml/rss/nyt/US.xml", "rss", "local", 6, "US", None, "national"),
    ("NPR - National", "https://feeds.npr.org/1003/rss.xml", "rss", "local", 6, "US", None, "national"),
    ("CBS News - Top", "https://www.cbsnews.com/latest/rss/main", "rss", "local", 6, "US", None, "national"),
    ("Guardian - US", "https://www.theguardian.com/us-news/rss", "rss", "local", 6, "US", None, "national"),
    ("BBC - UK", "https://feeds.bbci.co.uk/news/uk/rss.xml", "rss", "local", 6, "GB", None, "national"),
    ("Guardian - UK", "https://www.theguardian.com/uk/rss", "rss", "local", 6, "GB", None, "national"),
    ("Sky News - UK", "https://feeds.skynews.com/feeds/rss/uk.xml", "rss", "local", 6, "GB", None, "national"),
    ("Global News - Canada", "https://globalnews.ca/canada/feed/", "rss", "local", 6, "CA", None, "national"),
    ("ABC News Australia", "https://www.abc.net.au/news/feed/51120/rss.xml", "rss", "local", 6, "AU", None, "national"),
    ("Guardian - Australia", "https://www.theguardian.com/australia-news/rss", "rss", "local", 6, "AU", None, "national"),
    ("CNA - Singapore", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=10416", "rss", "local", 6, "SG", None, "national"),
    ("Straits Times - Singapore", "https://www.straitstimes.com/news/singapore/rss.xml", "rss", "local", 6, "SG", None, "national"),
    ("DW - Germany", "https://rss.dw.com/xml/rss-en-ger", "rss", "local", 6, "DE", None, "national"),
    ("The Local - Germany", "https://feeds.thelocal.com/rss/de", "rss", "local", 6, "DE", None, "national"),
    ("France 24 - France", "https://www.france24.com/en/france/rss", "rss", "local", 6, "FR", None, "national"),
    ("The Local - France", "https://feeds.thelocal.com/rss/fr", "rss", "local", 6, "FR", None, "national"),
        ("Japan Today - National", "https://japantoday.com/category/national/feed", "rss", "local", 6, "JP", None, "national"),
("Japan Times", "https://www.japantimes.co.jp/feed/", "rss", "local", 6, "JP", None, "mixed"),
    ("Daily Maverick", "https://www.dailymaverick.co.za/dmrss/", "rss", "local", 6, "ZA", None, "national"),
    ("IOL - South Africa", "https://www.iol.co.za/rss/iol/news/south-africa", "rss", "local", 6, "ZA", None, "national"),
    ("Punch - Nigeria", "https://punchng.com/feed/", "rss", "local", 6, "NG", None, "national"),
    ("Premium Times - Nigeria", "https://www.premiumtimesng.com/feed", "rss", "local", 6, "NG", None, "national"),
    ("Vanguard - Nigeria", "https://www.vanguardngr.com/feed/", "rss", "local", 6, "NG", None, "national"),
    ("Channels TV - Nigeria", "https://www.channelstv.com/feed/", "rss", "local", 6, "NG", None, "national"),
]


async def ensure_default_sources(db: AsyncSession) -> int:
    """Add any missing default source, and keep the location of existing ones in step with this list."""
    existing = {s.url: s for s in (await db.execute(select(NewsSource))).scalars()}
    added = 0
    for name, url, kind, category, priority, country, region, scope in DEFAULT_SOURCES:
        row = existing.get(url)
        if row is None:
            db.add(NewsSource(name=name, url=url, kind=kind, category=category, priority=priority, country=country, region=region, scope=scope))
            added += 1
        elif (row.country, row.region, row.scope) != (country, region, scope):
            row.country, row.region, row.scope = country, region, scope
    await db.flush()
    return added

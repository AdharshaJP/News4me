"""Fictional sample wire for development (USE_MOCK_NEWS=true). Publishers and events are invented;
URLs point at example.com. Includes story arcs (older + newer article) so "What Changed?" works
out of the box, and multi-outlet coverage so duplicate clustering has something to cluster."""
from datetime import datetime, timedelta, timezone

from app.news.providers import RawArticle

# (hours_ago, source, category, title, description)
_WIRE: list[tuple[float, str, str, str, str]] = [
    # --- Earlier in the week (gives the demo archive full papers for past days) ---
    (76, "Harbor Wire", "technology", "Satellite internet provider adds coverage across remote mountain regions",
     "A satellite internet provider said its new constellation now covers remote mountain regions, with early customers reporting stable video calls."),
    (80, "Fieldside Sports", "sports", "Hockey league announces expansion to two new cities for next season",
     "The national hockey league confirmed two expansion franchises will join next season, with stadium plans due by spring."),
    (84, "Pioneer Business Review", "business", "Shipping costs fall as container backlog clears at major ports",
     "Container shipping costs fell for the third month as port backlogs cleared, easing pressure on importers and retailers."),
    (88, "Meridian Post", "world", "Election commission publishes final voter roll ahead of regional vote",
     "The election commission published the final voter roll ahead of the regional vote, with observers invited to review the process."),
    (92, "Atlas Science Journal", "health", "Hospital study finds simple checklist cuts surgical infections",
     "A multi-hospital study found that a standard pre-surgery checklist cut infections by a fifth, and recommended wider adoption."),
    (96, "Deccan Dispatch", "india", "State government launches free bus travel scheme for women commuters",
     "A state government launched a free bus travel scheme for women commuters, with officials estimating strong uptake in the first month."),
    (100, "Stagelight", "entertainment", "Veteran composer to score the studio's next animated feature",
     "A veteran composer will write the score for the studio's next animated feature, the company announced on Monday."),
    (104, "Atlas Science Journal", "environment", "Coastal wetland restoration project shows early recovery of bird populations",
     "Conservationists reported that a coastal wetland restoration project is bringing back bird populations faster than expected."),
    (108, "Stagelight", "gaming", "Indie puzzle game tops download charts in its first week",
     "A small studio's puzzle game topped download charts in its first week, driven by word of mouth and positive reviews."),
    (110, "Deccan Dispatch", "education", "Universities agree shared online courses to widen access for rural students",
     "A group of universities agreed to share online courses, aiming to widen access for students in rural districts."),
    (112, "Meridian Post", "finance", "Pension funds shift towards infrastructure bonds as yields stay firm",
     "Large pension funds are shifting towards infrastructure bonds as yields stay firm, according to a new industry survey."),
    (114, "Northlight Times", "technology", "Phone makers promise seven years of software updates on new models",
     "Several phone makers promised seven years of software updates on their new models, a longer commitment than before."),
    # --- Arc: Lumen Labs / Atlas-2 (AI) ---
    (54, "Harbor Wire", "technology", "Lumen Labs teases Atlas-2 AI agent model ahead of launch event",
     "Lumen Labs teased an upcoming AI agent model called Atlas-2 ahead of a launch event, saying it will focus on enterprise workflows. No release date was given."),
    (30, "Harbor Wire", "technology", "Lumen Labs unveils Atlas-2 AI agent model for enterprise workflows",
     "Lumen Labs announced Atlas-2, an AI agent model designed to automate multi-step enterprise tasks. The company did not share pricing and said access will begin with a waitlist."),
    (3, "Harbor Wire", "technology", "Lumen Labs opens Atlas-2 registration and publishes pricing tiers",
     "Lumen Labs has opened registration for its Atlas-2 AI agent model and published pricing, including a Team tier at $20 per seat per month. The company has not said when the service will be available outside the United States."),
    (2.5, "Northlight Times", "technology", "Atlas-2 pricing revealed: Lumen Labs sets $20 Team tier for AI agents",
     "Lumen Labs revealed pricing for Atlas-2, its AI agent model, with a Team tier at $20 per seat per month and an enterprise plan by quote. Registration is now open in the United States."),
    (2, "Pioneer Business Review", "business", "Lumen Labs prices Atlas-2 agents, opens registration for enterprise customers",
     "Lumen Labs opened registration for Atlas-2 and listed a $20 per seat monthly Team tier, with custom enterprise pricing. Analysts say the AI agent market is getting crowded."),
    # --- Arc: Orbital Dynamics lunar flyby (Science) ---
    (60, "Atlas Science Journal", "science", "Orbital Dynamics completes crew training for crewed lunar flyby",
     "Orbital Dynamics said its four-astronaut crew has completed training for the planned crewed lunar flyby. Capsule tests are still ahead."),
    (40, "Atlas Science Journal", "science", "Orbital Dynamics schedules first crewed lunar flyby for March",
     "Orbital Dynamics said its first crewed lunar flyby is scheduled for March, with a crew of four astronauts. Engineers will run final capsule tests over the coming weeks."),
    (5, "Atlas Science Journal", "science", "Orbital Dynamics delays crewed lunar flyby to June after heat shield tests",
     "Orbital Dynamics has pushed its crewed lunar flyby from March to June after heat shield tests showed unexpected wear. The company says the crew of four remains unchanged and a new test date is being set."),
    # --- Arc: Rupay Labs (India + Startups) ---
    (36, "Deccan Dispatch", "india", "Bengaluru fintech Rupay Labs raises $40 million in Series B funding",
     "Bengaluru-based fintech startup Rupay Labs has raised $40 million in a Series B round led by two venture investors. The startup plans to hire engineers and expand its payments platform."),
    (6, "Deccan Dispatch", "india", "Rupay Labs expands to Singapore after Series B round",
     "Rupay Labs, the Bengaluru fintech startup that raised $40 million last month, is opening a Singapore office. Founders say the expansion targets cross-border payments for small businesses."),
    # --- Arc: Central bank (Finance) ---
    (28, "Pioneer Business Review", "finance", "Central bank holds interest rates steady, cites persistent inflation",
     "The central bank left its benchmark interest rate unchanged, citing persistent inflation. Governors said further data is needed before any change in policy."),
    (4, "Pioneer Business Review", "finance", "Central bank signals first rate cut could come in December as inflation eases",
     "The central bank signalled that a first interest rate cut could come in December after inflation eased to 3.1 percent. Officials stressed the decision depends on incoming data."),
    (4.5, "Meridian Post", "finance", "Rate cut hopes rise as central bank points to December after inflation eases",
     "Markets rallied after the central bank pointed to a possible December interest rate cut, with inflation easing to 3.1 percent. Officials said the path will depend on data."),
    # --- Arc: Climate framework (Environment) ---
    (32, "Meridian Post", "environment", "Coastal states agree draft emissions framework to cut carbon by 2035",
     "Delegates from coastal states agreed a draft framework to cut carbon emissions by 2035. The text still needs approval from each government."),
    (7, "Meridian Post", "environment", "Draft emissions framework faces opposition from three coastal states",
     "Three coastal states have said they oppose parts of the draft emissions framework, arguing that the 2035 carbon target is too costly. Negotiators say talks will continue next week."),
    # --- Multi-outlet world story (important event) ---
    (8, "Meridian Post", "world", "Regional summit reaches trade corridor agreement linking six nations",
     "Leaders at a regional summit signed an agreement creating a trade corridor linking six nations, covering ports, rail links and customs rules. Implementation is expected to begin next year."),
    (7.5, "Northlight Times", "world", "Six nations sign trade corridor deal at regional summit",
     "Six nations signed a trade corridor agreement at the regional summit, covering ports, rail and customs rules. Officials expect implementation to begin next year."),
    (7, "Harbor Wire", "world", "Trade corridor agreement signed by six nations after two-day summit",
     "A two-day regional summit ended with six nations signing a trade corridor agreement covering ports, rail links and customs. Implementation should start next year, officials said."),
    (14, "Northlight Times", "world", "Ceasefire talks resume in border region with mediators present",
     "Ceasefire talks resumed in the border region with international mediators present. Both sides described the discussions as constructive but gave no timeline."),
    (13.5, "Harbor Wire", "world", "Ceasefire talks restart in border region with mediators present",
     "Ceasefire talks restarted in the border region with international mediators present. Both sides described the discussions as constructive but gave no timeline."),
    # --- Technology ---
    (9, "Northlight Times", "technology", "Chipmaker begins volume production of 2-nanometre processors",
     "A leading chipmaker has begun volume production of 2-nanometre processors, promising faster smartphones and data center servers with lower power use."),
    (12, "Harbor Wire", "technology", "Cloud providers expand data center capacity to meet surging AI demand",
     "Major cloud computing providers announced new data center capacity to meet rising demand for AI workloads, citing shortages of power and specialised chips."),
    (20, "Northlight Times", "technology", "Security researchers warn of browser flaw affecting millions of users",
     "Cybersecurity researchers disclosed a browser vulnerability that could let attackers run code on visited pages. Vendors have released a patch and urge users to update."),
    (10, "Harbor Wire", "technology", "Open-source language model matches larger rivals on coding benchmarks",
     "A research collective released an open-source language model that matches much larger systems on several coding benchmarks, according to its published evaluation."),
    # --- Startups ---
    (11, "Deccan Dispatch", "startups", "Climate-tech startup Verdant Grid raises seed round for home batteries",
     "Climate-tech startup Verdant Grid raised a $6 million seed round to build home battery systems, with founders saying early pilots cut household power bills."),
    (18, "Pioneer Business Review", "startups", "Founders of delivery startup Quickbasket shut down after funding dries up",
     "The founders of grocery delivery startup Quickbasket said they will wind down operations after failing to close a new funding round."),
    # --- Business / finance ---
    (13, "Pioneer Business Review", "business", "Retail giant announces 4,000 layoffs as online sales shift",
     "A global retailer will cut 4,000 corporate jobs as shoppers move online, the company said, adding that it will keep investing in logistics."),
    (16, "Meridian Post", "finance", "Global stocks edge higher as investors await earnings season",
     "Stock markets edged higher on Thursday as investors positioned ahead of the earnings season, with banks and technology companies in focus."),
    # --- India ---
    (15, "Deccan Dispatch", "india", "Mumbai metro extension opens, cutting commute times for 300,000 riders",
     "A new metro extension in Mumbai opened to the public, which authorities say will cut commute times for about 300,000 daily riders."),
    (22, "Deccan Dispatch", "india", "Monsoon withdrawal begins early across northern India, forecasters say",
     "The India Meteorological Department said the monsoon has begun withdrawing early from northern India, with farmers watching reservoir levels."),
    # --- Science ---
    (17, "Atlas Science Journal", "science", "Astronomers detect rocky exoplanet with possible atmosphere",
     "Astronomers using a space telescope detected a rocky exoplanet that may have an atmosphere, a finding that will be followed up with further observations."),
    (26, "Atlas Science Journal", "science", "Study links deep-sea microbes to new class of antibiotics",
     "Researchers reported that microbes from deep-sea sediment produce compounds that could lead to a new class of antibiotics, though human trials are years away."),
    # --- Health ---
    (19, "Meridian Post", "health", "Late-stage vaccine trial shows 78 percent reduction in severe illness",
     "Results from a late-stage clinical trial show the vaccine reduced severe illness by 78 percent among participants, researchers said, pending peer review."),
    # --- Sports ---
    (6.5, "Fieldside Sports", "sports", "Riverside edge Highlands in extra time to win the cricket championship final",
     "Riverside beat Highlands by four runs in extra time to win the cricket championship final, with the captain scoring an unbeaten century."),
    (21, "Fieldside Sports", "sports", "Striker completes record transfer to Northgate United",
     "Northgate United completed the signing of the league's top scorer in a record transfer, the football club announced on Wednesday."),
    (27, "Fieldside Sports", "sports", "Tennis star withdraws from tournament with shoulder injury",
     "The tennis star withdrew from the upcoming tournament citing a shoulder injury and expects to return for the next season."),
    # --- Entertainment ---
    (23, "Stagelight", "entertainment", "Festival jury awards top prize to debut film about fishing village",
     "A debut film about a fishing village won the top prize at the international film festival, with the jury praising its performances."),
    (29, "Stagelight", "entertainment", "Streaming service renews hit drama series for third season",
     "The streaming service renewed its hit drama series for a third season, with the cast returning and production due to start in spring."),
    # --- Gaming ---
    (24, "Stagelight", "gaming", "Console maker reveals handheld with 12-hour battery for next month",
     "A major console maker revealed a new handheld gaming device with a 12-hour battery, set to go on sale next month alongside several launch games."),
    # --- Education ---
    (25, "Deccan Dispatch", "education", "Education board overhauls exam format to reduce rote learning",
     "The national education board announced an overhaul of the exam format for students, adding more application-based questions to reduce rote learning."),
    # --- Environment ---
    (31, "Atlas Science Journal", "environment", "Solar installations hit record as costs fall, energy agency reports",
     "Global solar installations reached a record this year as costs fell, according to an energy agency report, with renewable capacity outpacing coal."),
]


def sample_articles(now: datetime | None = None) -> list[RawArticle]:
    now = now or datetime.now(timezone.utc)
    out = []
    for i, (hours, source, category, title, desc) in enumerate(_WIRE):
        slug = "-".join(title.lower().split()[:7]).replace(",", "").replace("'", "")
        out.append(
            RawArticle(
                title=title, description=desc, content=None, category=category, source_name=source,
                url=f"https://example.com/{source.lower().replace(' ', '-')}/{slug}",
                source_url=f"https://example.com/{source.lower().replace(' ', '-')}",
                published_at=now - timedelta(hours=hours),
                image_url=f"https://picsum.photos/seed/news4me-{i}/960/540",
            )
        )
    return out


# Older fictional articles (8 to 14 days old). They exist only so demo readers have "last week" reading for the weekly
# report to compare with. They are outside the 5-day window, so they never appear in editions, and they are kept out of
# sample_articles() so the demo translation table does not need to cover them.
_HISTORY: list[tuple[float, str, str, str, str]] = [
    (200, "Fieldside Sports", "sports", "Riverside name captain for the cricket season opener",
     "Riverside named its captain for the cricket season opener, with the first match set for Saturday."),
    (214, "Fieldside Sports", "sports", "Tennis seed wins opening round at the autumn tournament",
     "The top seed won the opening round of the autumn tennis tournament in straight sets."),
    (228, "Fieldside Sports", "sports", "Football league announces new rule on stoppage time",
     "The football league announced a new rule on stoppage time, to start next season."),
    (240, "Atlas Science Journal", "science", "Telescope team publishes first images of a distant galaxy cluster",
     "A telescope team published the first images of a distant galaxy cluster, which astronomers will study for months."),
    (252, "Atlas Science Journal", "science", "Scientists map the genome of a rare alpine plant",
     "Scientists mapped the genome of a rare alpine plant, a step towards protecting it from climate change."),
    (264, "Meridian Post", "health", "Health ministry expands free screening programme",
     "The health ministry expanded its free screening programme to more districts, officials said."),
    (276, "Meridian Post", "world", "Border talks begin between two neighbouring governments",
     "Two neighbouring governments began border talks, with both sides calling the opening session constructive."),
    (290, "Deccan Dispatch", "india", "Chennai port handles record cargo volume this quarter",
     "Chennai port handled a record cargo volume this quarter, according to the port authority."),
    (304, "Atlas Science Journal", "environment", "River clean-up project removes tonnes of plastic",
     "A river clean-up project removed tonnes of plastic from the water, volunteers and officials said."),
    (318, "Stagelight", "entertainment", "Film festival announces its opening night lineup",
     "The film festival announced its opening night lineup, with a debut feature leading the programme."),
]


def sample_history_articles(now: datetime | None = None) -> list[RawArticle]:
    now = now or datetime.now(timezone.utc)
    out = []
    for i, (hours, source, category, title, desc) in enumerate(_HISTORY):
        slug = "-".join(title.lower().split()[:7]).replace(",", "").replace("'", "")
        out.append(RawArticle(
            title=title, description=desc, content=None, category=category, source_name=source,
            url=f"https://example.com/{source.lower().replace(' ', '-')}/{slug}",
            source_url=f"https://example.com/{source.lower().replace(' ', '-')}",
            published_at=now - timedelta(hours=hours), image_url=f"https://picsum.photos/seed/news4me-history-{i}/960/540",
        ))
    return out

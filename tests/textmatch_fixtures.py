"""Synthetic page texts for `textmatch.py` and the claims board's text merges (task M9-06).

All text is invented for the tests: a wire story about a flood in the fictional town of
Riverton, the same story under three outlets' different headers and footers (syndication), the
story with a paragraph cut, the same story rewritten in other words, an independent report of
the same event, an unrelated page, a post (the claims input) and a page that quotes the post in
full inside its own article.
"""

WIRE = (
    "RIVERTON (Wire) - About 1,200 people were evacuated from Riverton on Sunday after the "
    "Lowen river burst its banks following three days of heavy rain, regional officials said. "
    "Emergency crews used boats to reach families trapped on the upper floors of houses in the "
    "old town, where the water rose more than two metres in a few hours. "
    "The regional prefect said no deaths had been reported but that four people were taken to "
    "hospital with minor injuries. Schools in the district will stay closed until Wednesday, "
    "and the main bridge over the Lowen has been shut to traffic while engineers inspect it. "
    'Residents described a sudden surge of brown water shortly before dawn. "We had ten '
    'minutes to get out," said a baker whose shop on the market square was flooded to the '
    "ceiling. Volunteers opened the sports hall and two church halls as shelters, offering "
    "beds and hot meals to several hundred families. "
    "Meteorologists said the rainfall over the weekend was the highest recorded in the valley "
    "since measurements began, and warned that further showers were expected on Tuesday. "
    "The national government said it would release emergency funds for the affected towns, "
    "and insurers set up a hotline for claims. The river was expected to fall slowly over the "
    "coming days, the regional water authority said in a statement on Sunday evening."
)

CHROME = {
    "daily": (
        "The Daily Courier | Home | World | Regional | Sport | Weather | Subscribe now for "
        "unlimited access to local news.\nFlood forces mass evacuation in Riverton\n",
        "\nShare this story on social media. Related: Storm warnings across the north; How to "
        "claim flood damage from your insurer. Copyright The Daily Courier. All rights "
        "reserved. Cookie settings. Privacy policy. Contact the newsroom.",
    ),
    "herald": (
        "Valley Herald - your news, every day. Menu Search Log in. Breaking news: Riverton "
        "evacuated as river floods town centre. Updated 8 minutes ago.\n",
        "\nMore from the Valley Herald: Council approves new cycle lanes; Local team wins cup "
        "final. Advertisement. Sign up to our morning newsletter. Terms of use. About us. "
        "Jobs at the Herald.",
    ),
    "post": (
        "NORTHERN POST\nNews > Regional > Riverton\nThousands flee as Lowen floods Riverton. "
        "By our staff with agency reports. Published Sunday.\n",
        "\nComments are closed for this article. Most read: Price of bread rises again; New "
        "museum opens in the capital; Weather for the week ahead. Follow us. Northern Post "
        "Media Group. Accessibility statement.",
    ),
}

SYNDICATED = {name: head + WIRE + tail for name, (head, tail) in CHROME.items()}

# The wire story with its fourth paragraph (the quotes) cut: still one text.
CUT = WIRE.replace(
    'Residents described a sudden surge of brown water shortly before dawn. "We had ten '
    'minutes to get out," said a baker whose shop on the market square was flooded to the '
    "ceiling. Volunteers opened the sports hall and two church halls as shelters, offering "
    "beds and hot meals to several hundred families. ",
    "",
)

# The same facts in other words: a rewrite is not found (a stated limit).
REWRITTEN = (
    "Heavy rain over three days sent the Lowen river over its banks on Sunday, and officials "
    "in the region say roughly 1,200 residents of Riverton had to leave their homes. Rescue "
    "teams in boats picked up families stranded upstairs in the historic centre, as the flood "
    "climbed by over two metres within hours. Nobody died, according to the prefect, though "
    "four people needed hospital treatment for light injuries. Classes across the district "
    "are cancelled until Wednesday and the main bridge is closed pending checks by engineers. "
    "A local baker said the water reached the ceiling of his shop on the square and that his "
    "family had only minutes to escape. Shelters were set up in the sports hall and in two "
    "church halls. Forecasters described the weekend's rain as a valley record and expect "
    "more on Tuesday, while the government promised emergency money and insurers opened a "
    "claims line."
)

# An independent report of the same event: other words, other details.
INDEPENDENT = (
    "Riverton, Sunday. I spent the morning at the sports hall on Mill Lane, where the town's "
    "evacuees were arriving wet and exhausted. The council's emergency coordinator told me "
    "that by noon around 1,200 people had registered as evacuated, most of them from the "
    "streets between the market and the old mill. Red Cross volunteers were handing out "
    "blankets, soup and dry socks. A retired teacher who has lived by the river for forty "
    "years said she had never seen it rise so fast; her ground floor filled before she could "
    "move her photographs upstairs. Firefighters from three neighbouring towns came to help, "
    "and a helicopter lifted two people from a roof near the railway station. The coordinator "
    "said the hall could hold another three hundred people if the water kept rising overnight."
)

UNRELATED = (
    "The town council of Eastmere has approved plans for a new cycle network linking the "
    "railway station with the university campus and the hospital. The first section, along "
    "the canal towpath, is due to open next spring, and the council says the whole network "
    "will be finished within four years. Local businesses welcomed the plan, although some "
    "residents of the narrow streets near the cathedral worry about the loss of parking "
    "spaces. The council will hold three public meetings in March, and a consultation is open "
    "online until the end of April. Cycling groups said the network was a good start but "
    "asked for safer crossings on the ring road and more covered bicycle parking."
)

# The claims input: a post about the flood (at least MIN_WORDS words, so it is compared).
POST = (
    "BREAKING: Officials said 1,200 people were evacuated from Riverton on 3 May 2026 after the "
    'river flooded the old town overnight. The mayor called it "the worst flood in a century" '
    "and said the army has been sent in to guard the empty houses. Friends in the town say the "
    "water is still rising and the bridge has collapsed. Please share this so everyone knows "
    "how bad it really is, the news is not telling you the whole story."
)
SPAN_POST = "1,200 people were evacuated from Riverton"

# A page that reproduces the post in full inside its own short article.
QUOTING = (
    "Viral post on Riverton flood: what we know. A post shared thousands of times on Sunday "
    "reads: " + POST + " Our newsroom is checking the claims in the post with the regional "
    "authorities and will update this article."
)

PAGES = {
    "daily": ("https://www.dailycourier-news.com/regional/riverton-flood", SYNDICATED["daily"]),
    "herald": ("https://valleyherald.org/news/riverton", SYNDICATED["herald"]),
    "post": ("https://northernpost.net/regional/riverton-floods", SYNDICATED["post"]),
    "cut": ("https://shortnews.info/riverton", CUT),
    "rewritten": ("https://rewrites-daily.com/riverton-flood", REWRITTEN),
    "independent": ("https://riverton-reporter.com/evacuees", INDEPENDENT),
    "unrelated": ("https://eastmere-news.com/cycle-lanes", UNRELATED),
    "quoting": ("https://checkdesk.org/viral-riverton-post", QUOTING),
}

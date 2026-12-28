"""Everything Matinee can look for. Each picture category has four strengths; the user picks how strict to be.

Limit 0 keeps everything, 1 removes only extreme (strength 4), 2 also strong (3), 3 also mild (2), 4 removes any hint (1).
"""
import re

# id: (group, name, what it covers, picture prompts for the fast model, sound labels from AudioSet)
SCENES = {
    "fighting": ("Violence", "Fighting", "Punching, shoving, sword or fist fights", ["two people fighting", "a man punching another man", "a sword fight", "people attacking each other"], ["Slap, smack", "Whack, thwack", "Smash, crash"]),
    "weapons": ("Violence", "Weapons", "Guns, swords, knives, bows", ["a person pointing a gun", "a person holding a sword", "a person holding a knife as a weapon", "soldiers with rifles"], ["Gunshot, gunfire", "Machine gun", "Fusillade", "Cap gun"]),
    "killing": ("Violence", "Killing and death", "Someone killed or dying, dead bodies", ["a person being killed", "a dead body lying on the ground", "a person dying in someone's arms", "a person being stabbed"], []),
    "blood": ("Violence", "Blood and injuries", "Blood, wounds, gore", ["blood on a person's face", "a bloody wound", "gore", "a person covered in blood"], []),
    "torture": ("Violence", "Torture and execution", "Deliberate cruelty, whipping, hanging, crucifixion", ["a person being tortured", "a person tied up and beaten", "an execution"], ["Whip"]),
    "war": ("Violence", "War and battles", "Armies, battlefields, arena combat", ["a battlefield with soldiers fighting", "an army charging into battle", "gladiators fighting in an arena"], ["Artillery fire", "Battle cry"]),
    "disaster": ("Violence", "Explosions and crashes", "Explosions, fires, car crashes, disasters", ["a big explosion", "a car crash", "a burning building", "a person on fire"], ["Explosion", "Boom", "Skidding", "Fire"]),
    "animal_harm": ("Violence", "Animals hurt", "Animals attacked, killed or in pain", ["a dead animal", "an injured animal", "a person killing an animal"], ["Whimper (dog)", "Yip"]),

    "monsters": ("Scary", "Monsters and creatures", "Monsters, zombies, demons, dangerous beasts", ["a scary monster", "a zombie", "a demon", "a dragon attacking", "a creature with sharp teeth"], ["Roar", "Growling"]),
    "horror": ("Scary", "Creepy mood", "Dark, eerie or tense scenes built to frighten", ["a scary dark scene from a horror movie", "a creepy abandoned house at night", "a sinister figure in the shadows"], ["Scary music", "Theremin"]),
    "peril": ("Scary", "Danger and chases", "Someone chased, trapped, falling or drowning", ["a person running away in terror", "a person hanging from a cliff", "a person drowning", "a terrified person"], ["Heart sounds, heartbeat", "Gasp"]),
    "screaming": ("Scary", "Screaming and terror", "Screams of fear or pain", ["a person screaming in fear", "a terrified face"], ["Screaming", "Wail, moan", "Yell", "Shout"]),
    "supernatural": ("Scary", "Ghosts and the occult", "Ghosts, witchcraft, possession, séances", ["a ghost", "a witch casting a spell", "an occult ritual", "a possessed person"], []),
    "skulls": ("Scary", "Skulls and corpses", "Skeletons, skulls, graves, decay", ["a human skull", "a skeleton", "a rotting corpse", "an open grave"], []),
    "bugs": ("Scary", "Snakes, spiders and bugs", "Close-ups of crawling or slithering things", ["a snake", "a spider close up", "a swarm of insects"], ["Snake", "Hiss"]),
    "medical": ("Scary", "Needles and surgery", "Injections, operations, hospitals in crisis", ["a syringe needle injection", "a surgery operation"], []),
    "clowns": ("Scary", "Clowns, dolls and masks", "Creepy clowns, dolls or masked people", ["a creepy clown", "a creepy doll", "a person wearing a scary mask"], []),

    "affection": ("Romance", "Affection", "Hugs, hand-holding, gazing, flirting", ["a couple hugging romantically", "a couple holding hands", "a couple gazing into each other's eyes"], []),
    "kissing": ("Romance", "Kissing", "Any kiss on the lips", ["a couple kissing", "a man and a woman kissing on the lips"], []),
    "passion": ("Romance", "Passion and bedrooms", "Passionate embraces, couples in bed", ["a couple in bed together", "a couple passionately embracing", "a person undressing"], []),
    "sex": ("Romance", "Sexual scenes", "Sexual activity, shown or implied", ["a sex scene", "a couple having sex under the sheets"], []),
    "nudity": ("Romance", "Nudity", "Bare bodies, partial or full", ["a nude person", "a topless person", "a naked body from behind"], []),
    "revealing": ("Romance", "Revealing clothes", "Swimwear, underwear, low-cut or tight clothing, bare chests", ["a woman in a bikini", "a person in underwear", "a shirtless man", "a woman in a low-cut dress"], []),
    "innuendo": ("Romance", "Suggestive talk", "Sexual jokes or remarks", [], []),

    "alcohol": ("Substances", "Alcohol", "Drinking, drunkenness, bars", ["people drinking alcohol", "a bar with bottles of liquor", "a drunk person", "a glass of wine"], []),
    "smoking": ("Substances", "Smoking", "Cigarettes, cigars, pipes, vaping", ["a person smoking a cigarette", "a person smoking a cigar or pipe"], []),
    "drugs": ("Substances", "Drugs", "Drug use, dealing, pills", ["a person using drugs", "a person snorting powder", "a pile of pills"], []),
    "gambling": ("Substances", "Gambling", "Casinos, betting, card games for money", ["people gambling in a casino", "people playing poker for money"], []),

    "sadness": ("Themes", "Grief and sadness", "Crying, funerals, loss of a parent or pet", ["a person crying", "a funeral", "a grieving person"], ["Crying, sobbing", "Sad music"]),
    "cruelty": ("Themes", "Bullying and cruelty", "Humiliation, threats, abuse", ["a person bullying another", "a person threatening another person"], []),
    "captivity": ("Themes", "Kidnapping and captivity", "Abduction, slavery, prison, chains", ["a person tied up", "a person in chains", "a person locked in a cage"], []),
    "selfharm": ("Themes", "Suicide and self-harm", "Attempted, shown or discussed", ["a person about to jump off a ledge", "a noose"], []),
    "crime": ("Themes", "Crime", "Robbery, breaking in, police chases", ["a robbery", "a person being arrested"], ["Police car (siren)"]),
    "gross": ("Themes", "Gross-out and toilet humour", "Vomit, toilets, bodily jokes", ["a person vomiting", "a person on a toilet"], ["Burping, eructation", "Fart"]),
    "arguing": ("Themes", "Angry arguments", "Shouting matches, family rows", ["two people arguing angrily", "an angry person shouting"], ["Yell", "Shout"]),
    "racism": ("Themes", "Hate and discrimination", "Hateful treatment of a group of people", ["a hate group rally", "a swastika flag"], []),

    "flashing": ("Senses", "Flashing lights", "Rapid flashes or strobes (a help, not a medical test)", [], []),
    "loud": ("Senses", "Sudden loud noises", "Bangs and jump-scare stings. These are softened, not cut", [], []),
}
STRENGTHS = {1: "a hint", 2: "mild", 3: "strong", 4: "extreme"}

E1, V = r"\w*", r"[aeiou*@#$!-]"
# id: (name, example shown to the user, patterns). Order matters: the first group to claim a word keeps it.
WORDS = {
    "fword": ("The F-word", "f—", [rf"(?:mother|mutha|clusterf?)?\s?f[u*@#$!-][u*@#$!-]*[c*@#$!-]+k?{E1}", r"\w*fuck\w*", r"mother\s?f\W*\w*", r"fuk\w*", r"eff(?:ing?|ed)", r"eff off", r"f[-']+ing?", r"feck\w*", r"wtf", r"stfu"]),
    "slurs": ("Slurs", "racial and other slurs", [r"n[i*]gg(?:er|a|ah|uh|az|\*r|\*)s?", r"n\*{4,}\w*", r"pakis?", r"f[a*]gg?(?:ot)?s?", r"k[i*]kes?", r"sp[i*]cs?", r"ch[i*]nks?", r"d[y*]kes?", r"tr[a*]nn(?:y|ies)", r"ret[a*]rd(?:s|ed)?", r"wetbacks?", r"gooks?", r"coons?", r"gyps(?:y|ies)", r"ragheads?", r"half[- ]?breeds?"]),
    "strong": ("Strong swearing", "s—, a—hole, b—", [rf"(?:bull|horse|dip|chicken|holy|bat|ape|dog)?\s?sh{V}?[i*!]+[t*]+(?:s|e|ty|ter|head\w*|face\w*|hole\w*|house\w*|ting|storm|show|loads?|less)?", r"b[i*!]+t?ch\w*", r"biatch\w*", r"b\*+", r"s\*+t?", r"(?:dumb|jack|smart|bad|hard|fat|lazy|kick|half|candy)?-?ass(?:es|ed|holes?|hats?|wipes?)?", r"a(?:\*+|[$*]{2,})(?:hole)?s?", r"a-?hole?s?", r"arse(?:holes?|s)?", r"b[a*]st[a*]rds?", r"son of a (?:bitch|gun)", r"sonofabitch|sumbitch", r"(?-i:SOB)", r"w[a*]nk(?:s|ers?|ing)?", r"tossers?", r"sod off", r"bellends?", r"knobheads?", r"prats?", r"bollocks", r"bugger(?:ed|s|ing)?", r"twats?", r"c[u*]nts?", r"c\*{2,}", r"pricks?"]),
    "sexual": ("Sexual words", "sex, d—, wh—", [r"d[i*]cks?(?:(?:head|wad|face)\w*)?", r"c[o*]cks?(?:sucker\w*)?", r"p[u*]ss(?:y|ies)", r"tits?|titt(?:y|ies)", r"boobs?|boobies", r"wh[o*]r(?:e\w*|ing)", r"sluts?|slutty", r"hookers?", r"prostitut\w+", r"sex(?:y|ier|iest|ual\w*|es|ed|ing|iness|ists?|ism|t(?:s|ing|ed)|pots?)?", r"porn\w*", r"orgasm\w*", r"horny", r"blow\s?jobs?", r"hand\s?jobs?", r"mak(?:e|ing) love", r"mast[u]?rbat\w*", r"condoms?", r"penis\w*", r"vaginas?", r"breasts?", r"nipples?", r"naked", r"nude", r"rap(?:e|ed|ist|ing)", r"erections?", r"virgins?", r"virginity", r"seduc\w+", r"get(?:ting)? laid", r"balls (?:off|to)", r"horniest", r"lust(?:s|ed|ing|ful|fully|y)?", r"skank\w*", r"cum(?:s|ming)?", r"jizz\w*", r"dildos?", r"boners?", r"milfs?", r"shag(?:s|ged|ging)?", r"slags?"]),
    "deity": ("God’s name used in vain", "oh my G—, J— C—", [r"(?:oh?\s)?(?:my|dear|good|sweet) (?:god|lord)", r"g[o*]d\s?-?d[a*]m\w*", r"o+h?\s?m[iy]\s?go+d", r"god!", r"god almighty", r"god help (?:us|me|him|her|you|them)", r"goddam\w*", r"for (?:god'?s|christ'?s|pete'?s|heaven'?s) sakes?", r"(?:sweet |holy )?jesus(?: christ| h christ)?", r"christ(?: almighty)?", r"oh?,? (?:god|lord|jesus|christ)", r"swear to god", r"honest to god", r"by god", r"(?:good|great) (?:god|lord)", r"omg", r"holy (?:god|christ|mother of god|moses)"]),
    "mild": ("Mild swearing", "damn, hell, crap", [r"d(?:[a*]+mn|\*+m)(?:ed|it|s|ing|edest|ation|able)?", r"d\*+n?", r"dammit", r"(?:what|who|where|why|how) (?:in )?the hell", r"(?:go to|bloody|oh|like|raise|give 'em|as|to|the) hell", r"hell(?:hole|ish|uva|cat)?s?", r"h\*+l*", r"crap(?:s|py|ped|ping|tastic|load)?", r"pi[s*]+(?:ed|es|ing|y|er|pot)?(?: off)?", r"bloody", r"suck(?:s|ed|er|ers)?", r"screw(?:ed)? (?:you|him|her|it|them|up|this|that)", r"freak(?:in[g']?)", r"frick(?:in[g']?)?", r"friggin[g']?", r"flippin[g']?", r"douche\w*", r"badass"]),
    "threat": ("Killing and death talk", "kill, die, dead", [r"kill(?:s|ed|er|ers|ing|ings)?", r"murder\w*", r"d(?:ie|ies|ied|ying)", r"dead(?:ly)?", r"deaths?", r"corpses?", r"suicid\w+", r"slaughter\w*", r"massacre\w*", r"behead\w*", r"execut(?:e|ed|ion|ions|ioner)", r"tortur\w+", r"strangl\w+", r"stab(?:s|bed|bing)?", r"bleed(?:s|ing)?|bled", r"blood(?:shed|bath|thirsty)?", r"cut (?:his|her|your|their) throats?", r"shoot (?:him|her|you|them|me|us)", r"blow (?:your|his|her|their) (?:head|brains?)\w*", r"assassin\w*"]),
    "substance": ("Alcohol and drug words", "drunk, beer, weed", [r"drunk\w*", r"booze\w*", r"beers?", r"whisk(?:e?y|ies)", r"vodka", r"tequila", r"liquor", r"wine", r"cocaine", r"heroin", r"meth", r"marijuana", r"weed", r"stoned", r"junkies?", r"cigar(?:ette)?s?", r"crackheads?", r"hangover", r"hungover", r"rum", r"gin", r"champagne", r"brandy", r"drugs?", r"druggies?"]),
    "body": ("Potty words", "butt, pee, fart", [r"butts?(?:heads?|holes?)?", r"bums?", r"p(?:oo|oop)(?:s|ed|y|ing)?", r"pee(?:d|s|ing)?", r"farts?|fart(?:ed|ing)", r"turds?", r"boogers?", r"snot(?:ty)?", r"puk(?:e|ed|ing)", r"vomit\w*", r"barf\w*", r"burp\w*", r"toilets?", r"wee-?wee", r"weiners?|wieners?"]),
    "insult": ("Insults and unkind words", "stupid, idiot, shut up", [r"stupid(?:ity|ly|est)?", r"idiot\w*", r"dumb(?:er|est|y)?", r"dumm(?:y|ies)", r"morons?|moronic", r"imbeciles?", r"shut(?: the \w+)? up", r"shut (?:your|yer) (?:\w+ )?(?:mouth|trap|face)", r"losers?", r"jerks?", r"ugly", r"fat(?:so|ty)?", r"fools?", r"brats?", r"dorks?", r"hate(?:s|d)?(?: you)?", r"freaks?", r"crazy", r"insane", r"lunatics?", r"scum(?:bags?)?", r"pigs?", r"weirdos?", r"nerds?", r"creeps?", r"bimbos?", r"cowards?", r"pathetic", r"wimps?", r"sissy|sissies"]),
    "gentle": ("Gentle exclamations", "oh my goodness, gosh, heck", [r"(?:oh? )?my (?:goodness|gosh|word|stars|heavens?)(?: gracious)?", r"(?:oh? )?(?:goodness|gosh)(?: gracious| sakes?)?(?: me)?", r"(?:oh? )?golly", r"gee(?: whiz| wiz|z)?", r"jeez|geez|sheesh", r"heck", r"darn(?:ed|it)?", r"dang(?:ed|it)?", r"shoot", r"shucks", r"dagnabbit", r"doggone\w*", r"good (?:grief|gracious|heavens)", r"(?:oh? )?(?:for )?(?:heavens?|goodness)'?s?(?: sakes?)?", r"holy (?:cow|smokes?|moly|mackerel|crap|guacamole)", r"crikey", r"blimey", r"what on earth", r"oh (?:dear|boy|man|brother)", r"blast(?: it)?", r"drat"]),
}
# "Shoot", "blast" and the like also have innocent uses; these phrases are left alone.
INNOCENT = [r"\bhello\b", r"\bgod bless\b", r"\bkill(?:ing)? time\b", r"\bdead ?lines?\b", r"\bdead end\b", r"\bshoot(?:ing)? (?:star|stars|hoops|the film|a (?:movie|film|scene))\b", r"\bdie[- ]?hard\b", r"\bdied down\b",
            r"\bmoby dick\b", r"\bdick (?:van(?: dyke)?|tracy|grayson|clark|cheney|turpin|whittington|and jane)\b", r"\b(?:uncle|mister|mr|tom) dick\b", r"\btom dick and harry\b", r"\bpeppa pigs?\b", r"\bugly duckling\b", r"\bapril fools?\b", r"\bkiller whales?\b", r"\bdead sea\b", r"\b(?:root|ginger) beers?\b", r"\bblast furnace\b", r"\bthank goodness\b", r"\bcotton gin\b", r"\bdrug ?stores?\b", r"\bcum laude\b", r"\bshag (?:carpet|rug|pile)\b", r"\bslag heaps?\b", r"\bpussy ?(?:cat|cats|willow)\b", r"\bcock(?:pit|tail|roach)\w*", r"\bcock-?\s?a-?\s?doodle\S*", r"\bcocks? crow\w*", r"\bcock (?:the|your|that|a) (?:gun|hammer|pistol|rifle|weapon)\b", r"\b(?:blue|great|coal|marsh) tits?\b", r"\bnaked (?:eye|truth)\b", r"\bbloody (?:nose|knee|lip|finger|hand|mary)s?\b", r"\bspic and span\b", r"\bass and (?:a |the )?colt\b", r"\bass (?:and|or) (?:an |the )?ox\b", r"\box (?:and|or|nor) (?:an |the |his )?ass\b", r"\bcraps table\b", r"\b(?:shoot|play)(?:ing)? craps\b",
            # Faith and prayer are not swearing
            r"\bjesus'?s? name\b", r"\bjesus(?: christ)? (?:loves?|loved|is|was|said|says|saves?|saved|died|rose|came|comes|taught|healed|wept|lives|our|of nazareth)\b", r"\bchrist (?:is|was|has|the|our|said|died|rose|child|loves?)\b", r"\b(?:baby|lord|love|loves|thank|praise|follow|of|to|for|with|by|about|believe in) jesus(?: christ)?\b", r"\b(?:of|with|through) christ\b(?!')",
            r"\b(?:dear|good|oh) lord,? (?:we|bless|thank|please|hear|give|forgive|let|watch|protect|guide|i pray)\b", r"\bdear (?-i:Lord [A-Z][a-z]+)", r"(?<!oh )\bmy god (?:is|will|has) (?:good|great|with|faithful|my|able|mighty|never|always)\b", r"\bsuck(?:s|ed)? (?:in|on|up|the)\b", r"\bscrew(?:driver|s)\b", r"\bbutt(?:er|on)\w*", r"\bblood (?:type|pressure|test|bank|drive|orange)\b",
            r"\bguinea pigs?\b", r"\bballs? of\b", r"\ba bit\b", r"\bsex of the\b", r"\bbastard sword\b", r"\bcrazy about\b", r"\bfreak(?:ed|ing)? out\b", r"\bprick(?:ed|le)?s? (?:my|your|his|her) (?:finger|ears?)\b", r"\bpenned\b", r"\bchicken breasts?\b", r"\bmass\b", r"\bfuchsia\b", r"\bvirgin (?:mary|olive|wool)\b", r"\bblast off\b", r"\bfat chance\b"]


def compiled(custom=(), listed=True):
    out = [] if not listed else [(k, re.compile(r"(?<![\w*])(?<!\w')(?:" + "|".join(p) + r")(?![\w*])", re.I)) for k, (_, _, p) in WORDS.items()]
    mine = [re.escape(w.strip()).replace(r"\*", r"\w*") for w in custom if w.strip()]
    if mine:
        out.insert(0, ("custom", re.compile(r"(?<!\w)(?:" + "|".join(mine) + r")(?!\w)", re.I)))
    return out


INNOCENT_RE = re.compile("|".join(INNOCENT), re.I)


def _limits(**k):
    return {c: k.get(c, k.get(SCENES[c][0].lower(), 0)) for c in SCENES}


def _words(*on):
    return {w: w in on for w in WORDS}


ALL = tuple(WORDS)
PRESETS = {
    "toddler": {"name": "Age 3", "note": "Only the gentlest moments stay. Grown-up films get very short.",
                "scenes": _limits(violence=4, scary=4, romance=4, substances=4, themes=3, senses=4, sadness=3, affection=1), "words": _words(*ALL)},
    "little": {"name": "Age 6", "note": "Cartoon-level bumps are fine. Nothing frightening, no swearing at all.",
               "scenes": _limits(violence=3, scary=3, romance=3, substances=3, themes=2, senses=3, weapons=2, disaster=2, blood=4, kissing=2, affection=0, nudity=4, sex=4, passion=4, innuendo=4, selfharm=4, drugs=4),
               "words": _words("fword", "slurs", "strong", "sexual", "deity", "mild", "threat", "body", "insult", "substance")},
    "kid": {"name": "Age 9", "note": "Adventure stays. Gore, terror, bedrooms and swearing go.",
            "scenes": _limits(violence=2, scary=2, romance=3, substances=2, themes=1, senses=2, blood=3, torture=4, affection=0, kissing=1, nudity=4, sex=4, passion=4, innuendo=3, selfharm=4, drugs=3, weapons=1, war=1),
            "words": _words("fword", "slurs", "strong", "sexual", "deity", "mild")},
    "teen": {"name": "Age 13", "note": "Takes out graphic violence, sex, nudity and strong language.",
             "scenes": _limits(violence=1, scary=1, romance=2, substances=1, themes=0, senses=0, affection=0, kissing=0, revealing=1, nudity=4, sex=4, passion=3, blood=2, torture=2, selfharm=2, drugs=2),
             "words": _words("fword", "slurs", "strong", "sexual")},
    "family": {"name": "Just the worst", "note": "Swearing, nudity, sex and gore only.",
               "scenes": _limits(nudity=3, sex=4, passion=2, blood=2, torture=2), "words": _words("fword", "slurs", "strong", "deity")},
}

"""
DriveLegal v4 schema dictionary — VOCABULARY.

Everything a user can say is mapped onto a small closed vocabulary:
  NEG        words that negate ("no", "without", "illa", "nahi tha", "ledu", …) — any language
  TERMS      things: gear, documents, places, equipment, loads, people, signals …
  PREDS      actions / states: wear, have, park, cross, carry, fit, tamper …
  MODALITY   happened / hypothetical / reported / question / denied
Atoms (typed scene facts) are built from these in patterns.py.

Each lexeme is a regex fragment matched on a lower-cased clause. Native scripts (Devanagari,
Tamil) and romanised Indian languages sit next to English. Adding a language = adding lexemes here.
"""

NEG = [
    r"no", r"not", r"never", r"without", r"didn'?t", r"did not", r"don'?t", r"doesn'?t", r"wasn'?t", r"weren'?t",
    r"hadn'?t", r"isn'?t", r"aren'?t", r"haven'?t", r"forgot to", r"failed to", r"lacking", r"missing",
    r"expired", r"lapsed", r"invalid",
    # quantified negation: "neither of them wore a helmet", "nobody had a belt", "none of us"
    r"neither", r"nobody", r"no one", r"none of (?:them|us|the)", r"not one", r"nor",
    # Hindi / Hinglish / Punjabi / Marathi / Gujarati / Odia
    r"nahi", r"nahin", r"nai", r"bina", r"nathi", r"nathili", r"नहीं", r"बिना",
    # Tamil / Telugu / Kannada / Malayalam / Bengali
    r"illa", r"illai", r"podala", r"podalai", r"ledu", r"koledu", r"haakilla", r"vechilla", r"illya",
    r"chhara", r"chara", r"இல்லை", r"போடவில்லை",
    # Bengali bare negator ("chilo na" = "wasn't there")
    r"\bna\b",
    # Telugu negated-verb compounds ("pettukoledu" = didn't wear/put on) —
    # the leading "pettu/wear" stem already fires the PRED, so the compound
    # itself must also fire NEG or the clause never carries negation.
    r"pettukoledu", r"pettuko?ledu",
]

TERMS = {
    # gear
    "helmet": [r"helmets?", r"helmt", r"हेलमेट", r"ஹெல்மெட்"],
    "seatbelt": [r"seat ?belts?", r"belt", r"सीट ?बेल्ट"],
    "child_harness": [r"harness", r"child seat", r"car seat", r"booster seat", r"child restraint"],
    # documents
    "licence": [r"licen[cs]e", r"\bdl\b", r"लाइसेंस", r"உரிமம்"],
    "learner_licence": [r"learner'?s? (licen[cs]e|permit)", r"\bll\b", r"l[- ]board"],
    "rc": [r"\brc\b", r"registration( certificate)?", r"\bregistered\b"],
    "insurance": [r"insurance", r"bima", r"बीमा", r"காப்பீடு"],
    "puc": [r"\bpuc\b", r"pollution (under control |certificate|cert)\w*", r"emission certificate"],
    "permit": [r"permit"],
    "fitness": [r"fitness( certificate)?", r"\bfc\b"],
    "badge": [r"badge"],
    "fastag": [r"fast ?tag"],
    "hsrp": [r"hsrp", r"high[- ]security (registration )?plate"],
    "number_plate": [r"number ?plate", r"registration plate"],
    "fare_meter": [r"(fare )?meter"],
    # signals, signs, places
    "red_signal": [r"red (light|signal)", r"signal", r"traffic light", r"lal batti", r"सिग्नल"],
    "police_signal": [r"(cop|police\w*|constable|officer)\b.{0,30}\b(signal\w*|wave\w*|stop|hand)"],
    "sign": [r"sign(board)?"],
    "no_entry": [r"no[- ]entry"],
    "no_uturn": [r"no u[- ]?turn", r"u[- ]?turn.{0,20}(prohibited|not allowed|sign)"],
    "one_way": [r"one[- ]?way"],
    "wrong_side": [r"wrong (side|way|direction|lane)", r"opposite (side|lane|direction)", r"against (the )?traffic"],
    "zebra": [r"zebra( crossing)?", r"pedestrian crossing"],
    "footpath": [r"foot ?path", r"pavement", r"sidewalk"],
    "no_parking": [r"no[- ]parking", r"parking (is )?prohibited"],
    "bus_stop": [r"bus (stop|stand|bay)", r"taxi stand"],
    "fire_hydrant": [r"(fire )?hydrant"],
    "disabled_spot": [r"disabled (parking|spot|bay)", r"handicap\w* (parking|spot)", r"accessible parking"],
    "ev_spot": [r"ev (charging )?(spot|bay)", r"charging (spot|bay|point)"],
    "shoulder": [r"(hard )?shoulder"],
    "bus_lane": [r"bus[- ]?(only )?lane", r"brt lane", r"taxi lane"],
    "right_lane": [r"right ?most lane", r"right lane", r"fast lane", r"overtaking lane"],
    "highway": [r"highway", r"expressway", r"\bnh ?\d+", r"\becr\b", r"\bomr\b", r"bypass"],
    "silent_zone": [r"hospital", r"school", r"court", r"silen(ce|t) zone", r"no[- ]horn zone"],
    "level_crossing": [r"level crossing", r"railway (gate|crossing)"],
    "toll": [r"toll( plaza| booth| gate)?"],
    # people as objects
    "pedestrian": [r"pedestrians?", r"people crossing", r"someone (crossing|walking)", r"grand(mother|father|ma|pa)"],
    "cyclist": [r"cyclists?", r"cycle rider"],
    "ambulance": [r"ambulance", r"fire (engine|truck)", r"emergency vehicle"],
    "passenger": [r"passengers?", r"people", r"persons", r"kids", r"children", r"students"],
    "child": [r"\b[0-9]\b ?(year|yr)s?[- ]?old", r"baby", r"toddler", r"infant"],
    # equipment & modifications
    "silencer": [r"silencer", r"exhaust", r"muffler"],
    "pressure_horn": [r"pressure horn", r"air horn", r"multi[- ]?ton(ed|e) horn", r"musical horn", r"horn that plays music"],
    "horn": [r"horn", r"honk\w*", r"hooting"],
    "tint": [r"tint\w*", r"black film", r"sun ?film", r"dark (film|glass)"],
    "fog_lamp": [r"fog ?lamps?", r"fog ?lights?", r"auxiliary lamps?"],
    "led_hid": [r"\bhid\b", r"high[- ]intensity", r"colou?r[- ]changing (lights?|lamps?)", r"blinding lights?", r"beacon", r"flashing (red|blue)"],
    "bull_bar": [r"bull[- ]?bars?", r"crash[- ]?guards?"],
    "jammer": [r"jammer", r"radar detector", r"(speed )?camera detector"],
    "governor": [r"speed governor", r"speed limiter"],
    "headlight": [r"head ?lights?", r"head ?lamps?"],
    "aho": [r"\baho\b", r"always headlight on", r"\bdrl\b"],
    "mirror": [r"(rear[- ]?view )?mirrors?"],
    "reflector": [r"reflectors?", r"reflective tapes?", r"tail ?(lamp|light)"],
    "structure": [r"chassis", r"engine (swap|change)", r"(body )?colou?r change", r"structural", r"modified (body|chassis)"],
    "airbag": [r"air ?bags?"],
    "adas": [r"\badas\b", r"lane assist", r"automatic (emergency )?braking"],
    "battery": [r"ais[- ]?156", r"(cheap|uncertified|non[- ]?compliant) battery"],
    "retrofit": [r"retro ?fit\w*", r"(electric|ev) (motor )?kit", r"converted (it )?to electric", r"electric conversion"],
    "smoke": [r"black smoke", r"thick smoke", r"smok(e|ing) from", r"pumping out smoke"],
    "old_vehicle": [r"old diesel", r"diesel.{0,20}(10|15)\+? years", r"\b1[0-9]\b.{0,6}years? old (diesel|car|vehicle)"],
    "bs_norm": [r"\bbs[- ]?(iii|iv|3|4)\b", r"non[- ]?bs[- ]?(vi|6)"],
    # loads
    "load_hazardous": [r"gas cylinders?", r"lpg", r"chemicals?", r"acid", r"explosives?", r"fireworks", r"fuel drums?",
                       r"petrol cans?", r"inflammable", r"flammable", r"hazardous"],
    "load_projecting": [r"sticking out", r"projecting", r"protrud\w*", r"overhang\w*", r"\b(rods?|pipes?|poles?|bars?|tvs?|planks?|ladders?)\b.{0,30}\b(sticking out|out (of|from|beyond)|beyond|both sides|hanging out)\b"],
    "load_rooftop": [r"(on|tied to) (the )?roof", r"roof ?(carrier|rack|top)", r"rooftop", r"luggage on (the )?(roof|top)"],
    "load_weight": [r"\d+(\.\d+)?\s*(tonnes?|tons?|kg)", r"over ?weight", r"overload\w*", r"permitted weight"],
    "axle": [r"axle"],
    "footboard": [r"foot ?board", r"hanging (on|from) the (door|bus)", r"standing (on|at) the (door|step)"],
    "sunroof": [r"sun ?roof"],
    "indicator": [r"indicators?", r"blinkers?", r"turn signals?"],
}

PREDS = {
    "wear": [r"wear\w*", r"wore", r"put on", r"podala", r"pettukoledu", r"haakilla", r"vechilla", r"pindhi", r"lagayi", r"pehna", r"पहना", r"போட"],
    "have": [r"have", r"has", r"had", r"carry\w*", r"hold\w*", r"tha", r"thi", r"si", r"hota", r"nathi"],
    "drive": [r"driv\w*", r"drove", r"drvng", r"rid(e|ing)", r"rode", r"chala\w*", r"operat\w*", r"going", r"doing \d+"],
    "park": [r"park\w*", r"left (it|the|my|his|her)", r"kept"],
    "stop_on": [r"(stop\w*|stood|wait\w*|park\w*)( my| the| his| her| our)?( car| bike| scooter| vehicle| auto| bus| truck)?( right| just)? on"],
    "stop": [r"stop\w*", r"halt\w*"],
    "cross": [r"jump\w*", r"cross\w*", r"ran", r"went through", r"broke", r"tod\w*", r"skipp?\w*"],
    "enter": [r"enter\w*", r"went into", r"drove into"],
    "turn": [r"turn\w*", r"took a u"],
    "overtake": [r"overt(a|oo)k\w*", r"pass\w* (from|on) the left"],
    "change_lane": [r"chang\w* lanes?", r"switch\w* lanes?", r"cut (across|lanes?)", r"zig[- ]?zag\w*", r"weav\w*"],
    "use_phone": [r"(us(e|ed|ing)|talk\w*|tlkng|call\w*|text\w*|scroll\w*|film\w*|on)\b.{0,15}\b(phone|mobile|phn|whatsapp|reel)",
                  r"phone matladutunna", r"on a call", r"filming"],
    "headphones": [r"head ?phones?", r"ear ?phones?", r"ear ?buds?", r"air ?pods?"],
    "eat": [r"\beat\w*", r"\bate\b", r"makeup", r"make-up", r"shav\w*", r"comb\w*", r"groom\w*"],
    "drink": [r"drunk", r"drink\w*", r"alcohol", r"liquor", r"beer", r"whisky", r"daaru", r"daru", r"sharab\w*", r"pi ?ke", r"pee ?ke",
              r"tipsy", r"under the influence", r"नशे", r"नशा", r"🍺", r"🍻", r"🥃", r"🍷"],
    "drug": [r"drugs?", r"ganja", r"weed", r"high on", r"stoned"],
    "refuse_test": [r"refus\w*.{0,20}(breath|alcohol|blood|test|breathalyser|breathalyzer)", r"(breath|blood).{0,20}test.{0,20}refus\w*"],
    "speed": [r"speed\w*", r"over ?speed\w*", r"too fast", r"kmph", r"km/?h", r"mph", r"\d{2,3} in (a|the)? ?\d{2,3}"],
    "race": [r"\brac(e|ing)\b", r"drag rac\w*", r"speed trial"],
    "stunt": [r"stunt\w*", r"wheel(ie|y)", r"drift\w*", r"doughnut"],
    "fight": [r"fight", r"fought", r"punch\w*", r"slapp?\w*", r"threaten\w*", r"assault\w*", r"smash\w*", r"road rage", r"attack\w*"],
    "rash": [r"rash\w*", r"reckless\w*", r"dangerous(ly)? driv\w*", r"negligen\w*"],
    "collide": [r"\bhit\b", r"crash\w*", r"collid\w*", r"rammed", r"knocked", r"ran (over|into)", r"rear[- ]ended", r"bumped", r"scrap(e|ed)"],
    "flee": [r"fled", r"ran away", r"drove (off|away)", r"sped (off|away)", r"rode off", r"left the (scene|spot)", r"absconded",
             r"left without (reporting|telling|informing)"],
    "report": [r"report\w*", r"inform\w*"],
    "yield": [r"(give|gave|make|made|giv\w*) way", r"yield\w*", r"move aside", r"moved aside", r"stop(ped)? for"],
    "obstruct": [r"block\w*", r"obstruct\w*"],
    "splash": [r"splash\w*", r"sprayed (water|mud)"],
    "honk": [r"honk\w*", r"hoot\w*", r"blow\w* (the )?horn", r"\bhorn\b"],
    "fit": [r"fit\w*", r"install\w*", r"put (a|an|on)", r"added", r"modif\w*", r"has a", r"have a"],
    "tamper": [r"tamper\w*", r"disconnect\w*", r"disabl\w*", r"remov\w*", r"bypass\w*", r"rigg\w*"],
    "carry": [r"carry\w*", r"load\w*", r"transport\w*", r"tied", r"\d+ (people|passengers|kids|persons)"],
    "evade": [r"without paying", r"didn'?t pay", r"evad\w*", r"broke (the )?barrier"],
    "refuse_fare": [r"refus\w* (to (take|go)|the (ride|fare|trip))", r"won'?t go", r"cancel\w* (the )?(ride|trip)"],
    "overcharge": [r"overcharg\w*", r"charged (me )?(double|extra|more)", r"extra (cash|money)", r"asked for extra"],
    "open_door": [r"open\w* (my|the|his|her) (car )?door"],
    "abandon": [r"abandon\w*"],
    "reverse": [r"revers\w*", r"backed (up|down)"],
    "slow": [r"\bslow\w*", r"crawl\w*", r"below (the )?minimum"],
    "sleep": [r"sleep\w*", r"nodd\w* off", r"drows\w*", r"fatigue\w*", r"\d+ hours (straight|non[- ]stop|without rest)"],
    "take_without": [r"stole", r"stolen", r"took (it )?without (asking|permission)", r"joy ?ride"],
}

MODALITY = {
    "hypothetical": [r"\bwhat if\b", r"\bsuppose\b", r"\bhypothetically\b", r"\bif i (were|was|had)\b"],
    "reported": [r"\b(he|she|they|my \w+|someone|a friend|my \w+ who is a \w+) (said|says|told me)\b", r"\bi heard\b",
                 r"\bapparently\b", r"\bas a lawyer\b"],
    "question": [r"^\s*(can|is|are|does|do|should|will|would|could|what|how|why|when|which|who)\b"],
    "denied": [r"\b(actually|in fact) (i|he|she) (did|do|does|had|have|has|was) (have|wear)\b", r"\bi (did|do) have\b"],
}

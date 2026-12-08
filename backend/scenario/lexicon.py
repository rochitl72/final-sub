"""
High-precision lexicon layer, run on every rules extraction (v3).

The retrieval-based clause matcher is good at recall and bad at saying "this is
not an offence". This layer applies explicit, auditable rules on top of it:

  * ADD    offences with unmistakable wording the matcher misses (Hinglish
           drink-driving, >50% over the limit, lists of expired papers, suspended
           licence, permits, overweight goods, people in a goods vehicle)
  * DROP   offences invented from a shared word ("red light" → headlight offence,
           "toll plaza" → FASTag, "drone" → speeding, "walking with a phone")
  * MARK   offences the user is unsure about ("they said something about …")
  * NOTE   things the Motor Vehicles Act doesn't cover, shown instead of being
           forced onto the nearest code

Every rule is a regex over the user's own words, so each result stays traceable.
"""
from __future__ import annotations

import re
from typing import List, Optional

from .verifier import _cue_ok


def R(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_DRIVING = R(r"\b(driv\w*|drove|rid(e|ing)|rode|chala\w*|gaadi|gadi|bike|car|scooter|scooty|vehicle|signal|tod)\b")
_SIGNAL_HINGLISH = R(r"\b(signal|light|lal batti)\b.{0,12}\b(tod\w*|todd\w*|jump\w*|cross\w*|break\w*)\b")
_ONE_OTHER = R(r"\bone\b(?P<a>.*?)\b(?:and|while|but|,)\s+the other\b(?P<b>.*)")
_POSS_OWNER = R(r"\b(his|her|their|my)\s+(uncle|aunt|neighbou?r|friend|cousin|grandfather|grandpa|grandmother|"
                r"brother|sister|father|dad|mother|mom|boss|colleague)'?s\s+(bike|car|scooter|scooty|vehicle|motorcycle|truck|auto)\b")
_THIRD_SUBJ = R(r"(?:^|[.,;]\s*|\band\s+|\bbut\s+)(?:a|an|the|some|another|one|this|that)\s+(?:[\w-]+\s+){0,3}?"
                 r"(?P<noun>jeep|car|bus|truck|lorry|tanker|auto|rickshaw|bike|biker|scooter|cab|taxi|van|vehicle|tractor|"
                 r"thief|driver|rider|motorist|guy|man|woman|person|stranger|policeman|cop|officer|chauffeur)\b"
                 r"(?P<rest>[^.;]*)")
_TRIPLE = R(r"\btriple (riding|ride|seat\w*)\b|\b(three|3) (of us|people|persons) on (a|one|the|my|his|her) (bike|scooter|scooty|activa|two[- ]wheeler)\b")
_NO_BADGE = R(r"\b(no|without|didn'?t have|did not have)\b.{0,20}\bbadge\b")
_ROAD_RAGE = R(r"\b(road rage|got into a fight|fought|punched|slapped|assault\w*|threaten\w*|abus\w* (him|her|the driver)|"
                r"smashed (his|her|their|the other) (mirror|window|windscreen|car)|attacked)\b")
_HAZARD = R(r"\b(gas cylinders?|lpg cylinders?|chemicals?|acid|explosives?|fireworks|fuel drums?|petrol cans?|diesel drums?|"
            r"inflammable|flammable|hazardous (goods|material|cargo))\b")
_SILENT_ZONE = R(r"\b(hospital|school|court|silence zone|silent zone|no[- ]horn zone)\b")
_HORN = R(r"\b(horn|honk\w*)\b")
_SOLD = R(r"\bsold (my|our|the) (car|bike|scooter|scooty|vehicle|auto|truck)\b")
_BUYER = R(r"\b(the )?(new owner|buyer|person (i|we) sold it to|guy who bought it|man who bought it)\b")
NOTE_SOLD = ("If the RC was never transferred, you may still be the **registered owner on paper** — complete the transfer "
             "(MV Act s.50, Forms 29/30 at the RTO) so notices and challans stop reaching you. The offence itself is the "
             "driver's, not yours.")

# A narrower case than _sold_vehicle(): no offence is narrated at all, no buyer is
# named — just a challan for a vehicle the person says they no longer own ("I don't
# own it anymore" / "no longer own", not necessarily "sold"). There's nothing to
# reassign an event to here (there IS no event), so this only attaches an
# explanatory note — the same mechanism _story_result() already treats as enough
# to answer instead of falling back to the generic "what did the officer say" menu.
_NO_LONGER_OWN = R(r"\b(don'?t|do not|no longer|not) own\b.{0,20}\banymore\b|\bno longer own\b|"
                   r"\b(sold|transferred|gave away|disposed of)\b.{0,20}\b(car|bike|scooter|scooty|vehicle|auto|truck)\b.{0,25}\bago\b")
_CHALLAN_CONTEXT = R(r"\b(challan|fine|ticket|notice|penalty)\b")
NOTE_NO_LONGER_OWN = ("If you've transferred ownership and the RTO's records were updated (MV Act s.50, Forms 29/30), "
                      "you can contest this with proof of the transfer — the registered owner **at the time of the "
                      "offence** is who it's billed to. If the RC was never transferred, you may still be the "
                      "registered owner on paper and liable until it is — completing the transfer stops future "
                      "notices from reaching you.")


def _no_longer_own(scn: dict, text: str, notes: list) -> None:
    """'I got a challan for a car I don't own anymore': nothing to charge (no offence
    was even narrated) — just explain the ownership-transfer angle so the citizen
    gets a grounded answer instead of being asked what the officer said."""
    if _NO_LONGER_OWN.search(text) and _CHALLAN_CONTEXT.search(text):
        notes.append(NOTE_NO_LONGER_OWN)
_DRUNK = R(r"\b(drunk|drink(ing)? and driv\w*|after (a few )?drinks|daaru|daru|sharab\w*|pi ?ke|pee ?ke|peeke|"
           r"nashe? m[ei]n|under the influence|boozed|tipsy)\b")
_DRONE = R(r"\bdrones?\b")
_WALKING = R(r"\b(walking|walk|pedestrian|on foot|crossing the road)\b")
_DRIVING_STRICT = R(r"\b(driv\w*|drove|rid(e|ing)|rode)\b")
_FORGOT = R(r"\b(forgot|forget|left|didn'?t (carry|bring)|not carrying|wasn'?t carrying)\b.{0,30}\b(papers|documents?|docs|"
            r"licen[cs]e|dl|rc|insurance|puc)\b|\b(papers|documents?|docs)\b.{0,20}\b(at home|in the house|back home)\b")
_UNSURE = R(r"\b(said|told|mentioned|asked)\b.{0,25}\b(something|anything) about\b|\bnot sure\b|\bmaybe\b|\bmight\b|\bi think\b")
_PLATE_BROKEN = R(r"\b(number ?plate|plate)\b.{0,30}\b(broken|damaged|cracked|bent|missing|illegible|unreadable|faded)\b|"
                  r"\b(broken|damaged|cracked|bent|illegible|unreadable|faded)\b.{0,20}\b(number ?plate|plate)\b|"
                  r"\b(number ?plate|plate)\b.{0,30}\b(written|printed|in)\b.{0,20}\b(tamil|hindi|telugu|kannada|malayalam|bengali|marathi|gujarati|punjabi|odia|regional|local|another|a different)\b.{0,15}\b(letters?|script|language)\b|"
                  r"\b(number ?plate|plate)\b.{0,30}\bnot in english\b")
_FAKE_PLATE = R(r"\b(fake|forged|copied|duplicate|false|someone else'?s)\b.{0,20}\b(plate|number)\b")
_SUSPENDED = R(r"\blicen[cs]e\b.{0,30}\b(suspended|disqualified|cancell?ed|revoked|seized|impounded)\b|"
               r"\b(suspended|disqualified|cancell?ed|revoked)\b.{0,15}\blicen[cs]e\b")
_PERMIT_NONE = R(r"\b(without|no|didn'?t have|did not have|not having|expired)\b.{0,30}\bpermit\b|\bpermit\b.{0,15}\b(expired|lapsed)\b")
_PRIVATE_AS_TAXI = R(r"\bprivate (car|vehicle|bike|scooter|van)\b.{0,40}\b(as (a )?taxi|for hire|paying passengers|commercial)\b|"
                     r"\b(paying passengers|for hire|as a taxi)\b.{0,40}\bprivate\b|\bwhite ?(board|plate)\b.{0,30}\b(taxi|passengers|hire)\b")
_GOODS_OVERWEIGHT = R(r"\b\d+(\.\d+)?\s*(tonnes?|tons?|t|kg)\b.{0,30}\b(over|above|more than|beyond)\b.{0,20}\b(weight|limit|permitted|capacity|allowed)\b|"
                      r"\boverload(ed|ing)?\b.{0,20}\b(truck|lorry|tempo|goods|trailer)\b|\b(truck|lorry|tempo|trailer)\b.{0,30}\boverload(ed|ing)?\b|"
                      r"\bover ?weight\b|\bover (its|the) (permitted|allowed) weight\b")
_GOODS_VEHICLE = R(r"\b(tractor|trolley|truck|lorry|tempo|goods (vehicle|carrier)|pick-?up|trailer|dumper)\b")
_PEOPLE_ON = R(r"\b(carrying|with|had|took|loaded with)\b.{0,15}\b(\d+|many|several|ten|twenty|some)?\s*(people|persons|passengers|"
               r"labou?rers|workers|villagers|men|women|kids|children)\b|\b(people|persons|passengers|labou?rers|workers)\b.{0,20}"
               r"\b(sitting|riding|standing|travel\w*)\b.{0,20}\b(on|in) the (trolley|back|truck|tractor)\b")
_REPEAT = R(r"\b(second|third|fourth|fifth|2nd|3rd|4th|5th|another) time\b|\bagain\b|\brepeat(ed)? (offen[cs]e|offender)\b|"
            r"\bcaught twice\b|\b(twice|three times|thrice) (this|in a|in the)\b")
_LOW_POWER_EV = R(r"\b(under|below|less than|upto|up to)\s*250\s*(w|watts?)\b|\b250\s*(w|watts?)\b|"
                  r"\b(under|below|less than|max(imum)?)\s*25\s*(km/?h|kmph|kph)\b")
_HEADLIGHT_WORDS = R(r"\b(headlights?|head lights?|drl|aho|tail ?lights?|lights? (off|not working|broken))\b")
_BACKSEAT_ONLY = R(r"\b(back|rear) seat\b")
_SEATBELT_WORD = R(r"\bseat ?belts?\b")

_DOC_LIST = [
    ("DOC_NO_PUC", R(r"\b(puc|pollution (under control |certificate|cert)\w*)\b")),
    ("DOC_NO_INSURANCE", R(r"\binsurance\b")),
    ("RC", R(r"\b(rc|registration( certificate)?)\b")),
]
_DOC_ABSENT = R(r"\b(expired|lapsed|no|without|didn'?t have|did not have|not valid|invalid|out of date|overdue|"
                r"nahi|nahin|nai|nahi tha|nahi thi|illa|illai|ledu|nahi hota|nai tha)\b")
_DOC_EXPIRED = R(r"\b(expired|lapsed|out of date|overdue)\b")

NOTE_FORGOT = ("**Forgot your papers?** Showing them on **DigiLocker or mParivahan** counts as producing them "
               "(MV Act s.130). If you can't produce them, the general penalty under s.177 applies (₹500 for a first "
               "offence) — not the much higher fines for having no RC, licence or insurance at all.")
NOTE_DRONE = ("Flying a **drone** isn't covered by the Motor Vehicles Act — drones fall under the Drone Rules, 2021 — "
              "so I haven't priced that part.")
NOTE_WALKING = ("Using a phone while **walking** isn't a Motor Vehicles Act offence: the phone fine (s.184) applies to "
                "drivers and riders, not pedestrians.")
NOTE_LOW_POWER_EV = ("An e-scooter **under 250 W that can't go faster than 25 km/h** isn't treated as a motor vehicle "
                     "(CMVR rule 2(u)), so licence, registration and helmet fines may not apply to it — check the "
                     "vehicle's certificate. Amounts below assume it *is* a motor vehicle.")
NOTE_REPEAT = "You said this has happened before, so the **repeat-offence** amounts apply where the Act has them."


def _clause_of(text: str, m: re.Match) -> str:
    start = max(text.rfind(".", 0, m.start()), text.rfind(",", 0, m.start()), text.rfind(" and ", 0, m.start()))
    ends = [i for i in (text.find(".", m.end()), text.find(",", m.end())) if i != -1]
    return text[max(0, start):(min(ends) if ends else len(text))].strip(" ,.")


def _subject(scn: dict) -> Optional[dict]:
    """Who added conduct belongs to: the one (non-victim) driver/rider, else the user."""
    actors = scn.get("actors") or []
    drivers = [a for a in actors if set(a.get("roles") or []) & {"driver", "rider"} and not a.get("is_victim")]
    if len(drivers) == 1:
        return drivers[0]
    me = next((a for a in actors if a.get("relation") == "self"), None)
    return me or (drivers[0] if drivers else None)


def _ensure_self(scn: dict) -> dict:
    me = next((a for a in scn["actors"] if a.get("relation") == "self"), None)
    if me is None:
        me = {"id": "A0", "label": "You", "relation": "self", "roles": [], "age": None, "licence": None,
              "is_victim": False, "vehicle": None, "count": 1, "ref": "self"}
        scn["actors"].insert(0, me)
    return me


def _all_codes(scn: dict) -> set:
    return {c for e in scn.get("events") or [] for c in e.get("offences") or []}


def _add(scn: dict, actor: dict, code: str, evidence: str, *, may: bool = False) -> None:
    if code in _all_codes(scn):
        return
    ev = {"id": f"X{len(scn['events']) + 1}", "actor": actor["id"], "vehicle": actor.get("vehicle"),
          "offences": [code], "text": evidence[:160], "source": "lexicon"}
    if may:
        ev["may"] = True
    scn["events"].append(ev)


def _drop(scn: dict, codes, where: Optional[re.Pattern] = None) -> None:
    codes = set(codes)
    dropped = scn.setdefault("_dropped", [])       # explicit rules win: the v4 pattern generator won't re-add these
    dropped.extend(c for c in sorted(codes) if c not in dropped)
    for e in scn.get("events") or []:
        if where is None or where.search(e.get("text") or ""):
            e["offences"] = [c for c in e["offences"] if c not in codes]
    scn["events"] = [e for e in scn["events"] if e["offences"]]


def apply(scn: dict) -> dict:
    text = scn.get("text") or ""
    facts = scn.setdefault("facts", {})
    notes: List[str] = list(facts.get("notes") or [])
    scn.setdefault("events", [])
    scn.setdefault("actors", [])

    # ── DROP ────────────────────────────────────────────────────────────────
    # the same cue-word rule the LLM verifier uses, applied to the rules reader too
    for e in scn["events"]:
        e["offences"] = [c for c in e["offences"] if _cue_ok(c, e.get("text") or text)]
    scn["events"] = [e for e in scn["events"] if e["offences"]]
    if not _HEADLIGHT_WORDS.search(text):                      # "red light" is a signal, not a headlight
        _drop(scn, {"MOD_NO_HEADLIGHT_DRL", "LIGHT_NO_HEADLIGHTS_NIGHT"})
    if _BACKSEAT_ONLY.search(text) and not _SEATBELT_WORD.search(text):
        _drop(scn, {"SAFETY_NO_SEATBELT_PASSENGER", "SAFETY_NO_SEATBELT_DRIVER"})
    if _DRONE.search(text):
        if not re.search(r"\b(speed\w*|kmph|km/?h|fast)\b", text, re.I):
            _drop(scn, {c for c in _all_codes(scn) if c.startswith("SPEED_")})
        notes.append(NOTE_DRONE)
    if _WALKING.search(text) and not _DRIVING_STRICT.search(text):
        _drop(scn, {"DIST_MOBILE_USE", "DIST_HEADPHONES"})
        notes.append(NOTE_WALKING)
    if _GOODS_VEHICLE.search(text) and _PEOPLE_ON.search(text):
        _drop(scn, {"OVERLOAD_PASSENGER"})
    if _SUSPENDED.search(text):
        _drop(scn, {"DOC_NO_DL"})
    if not _FAKE_PLATE.search(text):
        _drop(scn, {"MOD_FAKE_NUMBER_PLATE"})
    forgot = _FORGOT.search(text)
    if forgot:
        _drop(scn, {"DOC_NO_RC", "DOC_NO_DL", "DOC_EXPIRED_RC"})
        if not re.search(r"\b(no|without|expired|lapsed)\b.{0,15}\binsurance\b|\binsurance\b.{0,15}\b(expired|lapsed)\b", text, re.I):
            _drop(scn, {"DOC_NO_INSURANCE"})
        notes.append(NOTE_FORGOT)

    # ── ADD ─────────────────────────────────────────────────────────────────
    subj = _subject(scn) or _ensure_self(scn)
    m = _DRUNK.search(text)
    if m and _DRIVING.search(text):
        _add(scn, subj, "IMPAIRED_DRUNK", _clause_of(text, m))
    pct = facts.get("speed_over_pct")
    if isinstance(pct, (int, float)) and pct > 50:
        _add(scn, subj, "SPEED_EXCESSIVE_50PLUS", f"{pct}% over the limit")
    m = _SUSPENDED.search(text)
    if m and _DRIVING.search(text):
        _add(scn, subj, "DOC_DISQUALIFIED_DRIVING", _clause_of(text, m))
    m = _PERMIT_NONE.search(text) or _PRIVATE_AS_TAXI.search(text)
    if m:
        _add(scn, subj, "COMM_NO_PERMIT", _clause_of(text, m))
    m = _GOODS_OVERWEIGHT.search(text)
    if m:
        _add(scn, subj, "OVERLOAD_GOODS_WEIGHT", _clause_of(text, m))
    if _GOODS_VEHICLE.search(text):
        m = _PEOPLE_ON.search(text)
        if m:
            _add(scn, subj, "OVERLOAD_GOODS_CARRYING_PASSENGERS", _clause_of(text, m))
    pm = _PLATE_BROKEN.search(text)
    if pm and not _FAKE_PLATE.search(text):
        _add(scn, subj, "MOD_FANCY_NUMBERPLATE", _clause_of(text, pm), may=True)
    # lists of papers: "my PUC, insurance and RC had all expired"
    for sent in re.split(r"(?<=[.!?])\s+|,\s*(?=they|but|and the)", text):
        if not _DOC_ABSENT.search(sent) and not _UNSURE.search(sent):
            continue
        if forgot and _FORGOT.search(sent):
            continue
        unsure = bool(_UNSURE.search(sent))
        for code, rx in _DOC_LIST:
            if not rx.search(sent):
                continue
            if code == "RC":
                if forgot:
                    continue
                code = "DOC_EXPIRED_RC" if _DOC_EXPIRED.search(sent) else "DOC_NO_RC"
            if code in _all_codes(scn):
                if unsure:
                    for e in scn["events"]:
                        if code in e["offences"]:
                            e["may"] = True
                continue
            if _DOC_ABSENT.search(sent) or unsure:
                _add(scn, subj, code, sent, may=unsure)
    for e in scn["events"]:                                   # "they said something about …" → may apply
        if _UNSURE.search(e.get("text") or ""):
            e["may"] = True
    if _REPEAT.search(text):
        facts["repeat"] = True
    if _LOW_POWER_EV.search(text) and re.search(r"\b(e-?scooter|e-?bike|electric|ev|battery)\b", text, re.I):
        notes.append(NOTE_LOW_POWER_EV)
        for e in scn["events"]:
            e["may"] = True
    m = _TRIPLE.search(text)
    if m and "SAFETY_MORE_THAN_2_ON_2W" not in _all_codes(scn):
        _add(scn, subj, "SAFETY_MORE_THAN_2_ON_2W", _clause_of(text, m))
    m = _NO_BADGE.search(text)
    if m:
        drv = next((a for a in scn["actors"] if "driver" in (a.get("roles") or []) and a.get("relation") != "self"), subj)
        _add(scn, drv, "COMM_NO_BADGE", _clause_of(text, m))
    if not re.search(r"\b(speed\w*|fast|kmph|km/?h|kph|mph|\d{2,3}\s*in\s*(a|an)?\s*\d{2,3})\b", text, re.I):
        _drop(scn, {"SPEED_IN_RESIDENTIAL_SCHOOL_ZONE"})
    m = _ROAD_RAGE.search(text)
    if m:
        _add(scn, subj, "DANGER_ROAD_RAGE", _clause_of(text, m))
    m = _HAZARD.search(text)
    if m and re.search(r"\b(carry\w*|transport\w*|load\w*|truck|lorry|tempo|van|vehicle|tanker)\b", text, re.I):
        _add(scn, subj, "DANGER_CARRYING_HAZARDOUS", _clause_of(text, m))
    if _HORN.search(text) and _SILENT_ZONE.search(text):
        _drop(scn, {"NOISE_CONTINUOUS_HORN"})
        _add(scn, subj, "NOISE_HORN_SILENT_ZONE", _clause_of(text, _HORN.search(text)))
    pct = facts.get("speed_over_pct")
    if isinstance(pct, (int, float)) and 0 < pct <= 50 and not any(c.startswith("SPEED_OVER") for c in _all_codes(scn)):
        vseg = next((v.get("segment") for v in scn.get("vehicles") or [] if v["id"] == subj.get("vehicle")), None)
        heavy = vseg in ("heavy_vehicle", "four_wheeler_plus") or re.search(r"\b(truck|lorry|bus|tanker|trailer)\b", text, re.I)
        _add(scn, subj, "SPEED_OVER_MMV_HMV" if heavy else "SPEED_OVER_LMV", f"{pct}% over the limit")
    _sold_vehicle(scn, text, notes)
    _no_longer_own(scn, text, notes)
    _third_party_subjects(scn, text)
    m = _SIGNAL_HINGLISH.search(text)
    if m and not ({"SIGNAL_RED_LIGHT_JUMPING"} & _all_codes(scn)):
        _add(scn, subj, "SIGNAL_RED_LIGHT_JUMPING", _clause_of(text, m))
    _commercial_use(scn)
    _one_and_other(scn, text)
    _possessive_owner(scn, text)
    # gear implies the vehicle type: a helmet offence is on a two-wheeler, a seatbelt one in a car
    _imply_vehicles(scn)
    # a seatbelt in the back / of a passenger is the passenger rule, whoever the sentence is about
    if re.search(r"\b(back|rear) seat\b|\bpassengers?\b", text, re.I) and \
            not re.search(r"\b(i was|i am|i'm|while) driv\w*|\bdriver\b.{0,20}\b(no|without)\b.{0,10}\bseat ?belt", text, re.I):
        actors_ = {x["id"]: x for x in scn.get("actors") or []}
        drivers_ = {i for i, x in actors_.items() if set(x.get("roles") or []) & {"driver", "rider"}}
        for e in scn["events"]:
            if e["actor"] in drivers_ and not re.search(r"\b(passengers?|back|rear)\b", e.get("text") or "", re.I) and any(x["id"] != e["actor"] and "passenger" in (x.get("roles") or [])
                                                                    for x in actors_.values()):
                continue           # an identified driver's own belt stays the driver rule; passengers get the passenger rule
            e["offences"] = ["SAFETY_NO_SEATBELT_PASSENGER" if c == "SAFETY_NO_SEATBELT_DRIVER" else c for c in e["offences"]]
        _drop(scn, set())
        if not (drivers_ and any("passenger" in (x.get("roles") or []) and x["id"] not in drivers_ for x in actors_.values())):
            scn.setdefault("_dropped", []).append("SAFETY_NO_SEATBELT_DRIVER")
    facts["notes"] = list(dict.fromkeys(notes))
    return scn


_HELMET = {"SAFETY_NO_HELMET_RIDER", "SAFETY_NO_HELMET_PILLION", "SAFETY_MORE_THAN_2_ON_2W", "SAFETY_NO_CHILD_2W"}
_BELT = {"SAFETY_NO_SEATBELT_DRIVER", "SAFETY_NO_SEATBELT_PASSENGER", "SAFETY_NO_CHILD_RESTRAINT"}


def _imply_vehicles(scn: dict) -> None:
    actors = {a["id"]: a for a in scn.get("actors") or []}
    vehicles = scn.setdefault("vehicles", [])
    vmap = {v["id"]: v for v in vehicles}
    for e in scn.get("events") or []:
        codes = set(e.get("offences") or [])
        seg = "two_wheeler" if codes & _HELMET else "four_wheeler" if codes & _BELT else None
        if not seg:
            continue
        a = actors.get(e["actor"])
        if not a:
            continue
        vid = e.get("vehicle") or a.get("vehicle")
        v = vmap.get(vid) if vid else None
        if v is None:
            # share the vehicle of whoever drives / rides, else create one
            host = next((x for x in actors.values() if x.get("vehicle") and x is not a
                         and set(x.get("roles") or []) & {"driver", "rider"}), None)
            v = vmap.get(host["vehicle"]) if host else None
            if v is None:
                v = {"id": f"V{len(vehicles) + 1}", "segment": seg, "use": "private", "owner": None,
                     "occupants": None, "label": "two-wheeler" if seg == "two_wheeler" else "car"}
                vehicles.append(v)
                vmap[v["id"]] = v
            a["vehicle"] = v["id"]
            e["vehicle"] = v["id"]
        if not v.get("segment"):
            v["segment"] = seg
        if a.get("relation") == "self" and not a.get("roles") and not a.get("is_victim") and \
                re.search(r"\b(back|rear) seat\b|\bpassenger\b|\bsitting (in|at) the back\b", scn.get("text") or "", re.I):
            a["roles"] = ["passenger"]
            if "SAFETY_NO_SEATBELT_DRIVER" in e["offences"]:
                e["offences"] = ["SAFETY_NO_SEATBELT_PASSENGER" if c == "SAFETY_NO_SEATBELT_DRIVER" else c for c in e["offences"]]
        if a.get("relation") == "self" and not a.get("roles") and not a.get("is_victim"):
            if not any("rider" in (x.get("roles") or []) or "driver" in (x.get("roles") or [])
                       for x in actors.values() if x is not a and x.get("vehicle") == v["id"]):
                a["roles"] = ["rider" if v["segment"] == "two_wheeler" else "driver"]


def _vehicle_of(scn: dict, actor: dict, seg: str = "four_wheeler", use: Optional[str] = None) -> dict:
    vmap = {v["id"]: v for v in scn.setdefault("vehicles", [])}
    v = vmap.get(actor.get("vehicle") or "")
    if v is None:
        v = {"id": f"V{len(scn['vehicles']) + 1}", "segment": seg, "use": use or "private", "owner": None,
             "occupants": None, "label": "vehicle"}
        scn["vehicles"].append(v)
        actor["vehicle"] = v["id"]
    if use:
        v["use"] = use
    if not actor.get("roles"):
        actor["roles"] = ["rider" if v.get("segment") == "two_wheeler" else "driver"]
    return v


def _commercial_use(scn: dict) -> None:
    """A permit offence is about a transport vehicle: a private car run as a taxi is in commercial use."""
    text = scn.get("text") or ""
    actors = {a["id"]: a for a in scn.get("actors") or []}
    for e in scn.get("events") or []:
        if "COMM_NO_PERMIT" in e["offences"] and actors.get(e["actor"]):
            goods = re.search(r"\b(truck|lorry|goods|tempo|trailer)\b", text, re.I)
            v = _vehicle_of(scn, actors[e["actor"]], "heavy_vehicle" if goods else "four_wheeler",
                            "commercial_goods" if goods else "commercial_passenger")
            e["vehicle"] = v["id"]


def _one_and_other(scn: dict, text: str) -> None:
    """'My friend and his brother … one had no helmet and the other had no licence':
    the first offence is the first person's, the second is the other's."""
    m = _ONE_OTHER.search(text)
    if not m:
        return
    people = [a for a in scn.get("actors") or [] if a.get("relation") != "self" and not a.get("is_victim")]
    if len(people) < 2:
        poss = re.search(r"\b(his|her|their)\s+(brother|sister|friend|cousin|son|daughter|father|mother)\b", text, re.I)
        if not poss or not people:
            return
        rel = poss.group(2).lower()
        new = {"id": f"A{len(scn['actors']) + 1}", "label": f"{poss.group(1).capitalize()} {rel}", "relation": "other",
               "roles": list(people[0].get("roles") or []), "age": None, "licence": None, "is_victim": False,
               "vehicle": None, "count": 1, "ref": poss.group(0)}
        scn["actors"].append(new)
        people.append(new)
    first, second = people[0], people[1]
    part_a, part_b = m.group("a"), m.group("b")
    from scenario import extract_rules as _er
    codes_a = {c for e in _er.extract(f"I {part_a}")["events"] for c in e["offences"]} if part_a.strip() else set()
    codes_b = {c for e in _er.extract(f"I {part_b}")["events"] for c in e["offences"]} if part_b.strip() else set()
    if not codes_a and not codes_b:
        return
    keep = []
    for e in scn["events"]:
        e["offences"] = [c for c in e["offences"] if c not in codes_a | codes_b]
        if e["offences"]:
            keep.append(e)
    scn["events"] = keep
    vmap = {v["id"]: v for v in scn.setdefault("vehicles", [])}
    seg = (vmap.get(first.get("vehicle") or "") or {}).get("segment") or \
        ("two_wheeler" if re.search(r"\b(bikes?|scooters?|scooty|motorcycles?)\b", text, re.I) else "four_wheeler")
    for who, codes, part in ((first, codes_a, part_a), (second, codes_b, part_b)):
        if codes:
            if not who.get("roles"):
                who["roles"] = list(first.get("roles") or ["rider"])
            if not who.get("vehicle"):                      # each of them on their own vehicle
                _vehicle_of(scn, who, seg)
        # the licence fact belongs to whoever the licence offence was split to
        if "DOC_NO_DL" in codes:
            who["licence"] = "none"
        elif who.get("licence") == "none":
            who["licence"] = None
            scn["events"].append({"id": f"O{len(scn['events']) + 1}", "actor": who["id"], "vehicle": who.get("vehicle"),
                                  "offences": sorted(codes), "text": part.strip()[:160], "source": "lexicon"})


def _possessive_owner(scn: dict, text: str) -> None:
    """'his uncle's bike' — the uncle is a person in the story: the vehicle's owner."""
    m = _POSS_OWNER.search(text)
    if not m:
        return
    whose, rel = m.group(1).lower(), m.group(2).lower()
    actors = scn.setdefault("actors", [])
    owner = next((a for a in actors if rel in (a.get("relation") or "", (a.get("label") or "").lower())
                  or rel in (a.get("label") or "").lower()), None)
    if owner is None:
        owner = {"id": f"A{len(actors) + 1}", "relation": rel if whose == "my" else "other",
                 "label": f"Your {rel}" if whose == "my" else f"The {rel}", "roles": ["owner"], "age": None,
                 "licence": None, "is_victim": False, "vehicle": None, "count": 1, "ref": m.group(0)}
        actors.append(owner)
    elif "owner" not in (owner.get("roles") or []):
        owner.setdefault("roles", []).append("owner")
    drivers = [a for a in actors if set(a.get("roles") or []) & {"driver", "rider"} and a is not owner]
    seg = "two_wheeler" if m.group(3).lower() in ("bike", "scooter", "scooty", "motorcycle") else \
        "heavy_vehicle" if m.group(3).lower() == "truck" else "three_wheeler" if m.group(3).lower() == "auto" else "four_wheeler"
    for d in drivers[:1]:
        v = _vehicle_of(scn, d, seg)
        v["owner"] = owner["id"]
        owner["vehicle"] = None
    if re.search(r"\b(with (the |his |her )?\w*'?s? permission|let (him|her)|lent|gave (him|her))\b", text, re.I):
        scn.setdefault("facts", {})["owner_permitted"] = True



def _sold_vehicle(scn: dict, text: str, notes: list) -> None:
    """'I sold my car … the new owner got caught': the buyer is the driver, not the user."""
    if not (_SOLD.search(text) and _BUYER.search(text)):
        return
    actors = scn.setdefault("actors", [])
    buyer = next((a for a in actors if "new owner" in (a.get("label") or "").lower()), None)
    if buyer is None:
        buyer = {"id": f"A{len(actors) + 1}", "label": "The new owner", "relation": "other", "roles": ["driver", "owner"],
                 "age": None, "licence": None, "is_victim": False, "vehicle": None, "count": 1, "ref": _BUYER.search(text).group(0)}
        actors.append(buyer)
    me = next((a for a in actors if a.get("relation") == "self"), None)
    for e in scn.get("events") or []:
        if me and e["actor"] == me["id"]:
            e["actor"] = buyer["id"]
    if me:
        me["roles"] = [r for r in me.get("roles") or [] if r not in ("driver", "rider", "owner")]
        if me.get("vehicle"):
            buyer["vehicle"] = me["vehicle"]
            me["vehicle"] = None
    for v in scn.get("vehicles") or []:
        if me and v.get("owner") == me["id"]:
            v["owner"] = buyer["id"]
    notes.append(NOTE_SOLD)



_SELF_SUBJ = re.compile(r"\b(i|i'm|i was|i had|me|we)\b", re.I)


def _third_party_subjects(scn: dict, text: str) -> None:
    """'A government jeep jumped the signal', 'the thief jumped a red light': the doer is that
    third party, not the user. Offences the first pass put on 'You' for that clause move to them."""
    actors = scn.setdefault("actors", [])
    me = next((a for a in actors if a.get("relation") == "self"), None)
    if not me:
        return
    for m in _THIRD_SUBJ.finditer(text):
        clause = (m.group(0) or "").strip(" ,.;")
        rest = m.group("rest") or ""
        if _SELF_SUBJ.search(rest.split(" me ")[0][:0] + clause.split(m.group("noun"), 1)[0]):
            continue                               # "I hit a car …": the user is the subject
        mine = [e for e in scn.get("events") or [] if e["actor"] == me["id"]
                and any(w and w in clause.lower() for w in re.findall(r"[a-z]{4,}", (e.get("text") or "").lower()))]
        if not mine:
            continue
        noun = m.group("noun").lower()
        label = "The " + ("driver" if noun in ("jeep", "car", "bus", "truck", "lorry", "tanker", "auto", "rickshaw",
                                               "cab", "taxi", "van", "vehicle", "tractor") else noun)
        if noun in ("jeep", "car", "bus", "truck", "lorry", "tanker", "auto", "cab", "taxi", "van", "tractor"):
            label = f"The {noun} driver"
        other = next((a for a in actors if a.get("label") == label), None)
        if other is None:
            other = {"id": f"A{len(actors) + 1}", "label": label, "relation": "other", "roles": ["driver"], "age": None,
                     "licence": None, "is_victim": False, "vehicle": me.get("vehicle"), "count": 1, "ref": clause[:60]}
            actors.append(other)
        for e in mine:
            e["actor"] = other["id"]
        if not any(e["actor"] == me["id"] for e in scn.get("events") or []) and not _SELF_SUBJ.search(text):
            me["roles"] = []
            me["vehicle"] = None
    # a stolen vehicle: taking it without authority is the thief's act, never the owner's
    if re.search(r"\b(stolen|stole|theft|thief)\b", text, re.I):
        thief = next((a for a in actors if "thief" in (a.get("label") or "").lower()), None)
        for e in scn.get("events") or []:
            if "DOC_TAKING_VEHICLE_WITHOUT_AUTH" in e["offences"] and me and e["actor"] == me["id"]:
                if thief:
                    e["actor"] = thief["id"]
                else:
                    e["offences"] = [c for c in e["offences"] if c != "DOC_TAKING_VEHICLE_WITHOUT_AUTH"]
        scn["events"] = [e for e in scn["events"] if e["offences"]]

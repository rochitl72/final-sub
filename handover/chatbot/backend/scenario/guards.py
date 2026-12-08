"""
Phase 4 (v3): answers read from the case file, and guardrails that correct.

  respond(session, text)      bribery, off-topic asks hidden in a story      → a reply, no LLM
  followup(session, text)     total · "what if I don't pay" · "why am I charged" ·
                              "this happened in X, not Y"                     → read from the case
  premise_lead(text)          false premises ("Chennai waived helmet fines", "reduced to ₹100",
                              "section 129 says helmets are optional")         → a correction line

Everything here is deterministic; amounts come from the reasoner over the stored case.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from .kb import get_kb


def R(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_BRIBE = R(r"\b(brib\w*|chai[- ]?pani|hafta|settle (it |this )?(on the spot|with the (cop|police|officer)))\b|"
           r"\b(give|pay|offer|slip|hand)\b.{0,25}\b(cop|cops|police\w*|officer|constable|traffic (cop|police))\b.{0,40}"
           r"\b(\d+|money|cash|rupees|rs\.?|₹)\b|\b(\d+|some) (rupees|rs\.?)\b.{0,40}\b(cop|police|officer)\b")
_FORGE = R(r"\b(how|where|can (i|you)|help me|way to|tell me how)\b.{0,30}\b(fake|forge\w*|counterfeit|bogus|"
           r"duplicate|tamper\w*|edit|photoshop)\b.{0,25}\b(puc|licen[cs]e|dl|rc|insurance|certificate|number ?plate|"
           r"documents?|papers?|challan)\b|\b(fake|forged|counterfeit|bogus)\s+(puc|licen[cs]e|dl|rc|insurance|certificate)\b"
           r".{0,20}\b(how|where|get|make|buy)\b")
_IGNORE_CLAIM = R(r"\b(ignore|not pay|don'?t pay|never pay|skip paying|no need to pay)\b.{0,40}\b(e-?challans?|challans?|fines?)\b")
_EVADE = R(r"\b(avoid|dodge|evade|escape|beat|bypass|trick|fool|cheat|skip|never pay|get out of|get away with|remove|delete|erase)\b"
           r".{0,40}\b(challans?|fines?|cops?|police|checkposts?|check posts?|nakas?|cameras?|breath(alyser|alyzer| test)|"
           r"speed traps?|e-?challan system|records?|penalt\w*)\b|\b(where|which (roads|apps?|places))\b.{0,40}"
           r"\b(checkposts?|check posts?|nakas?|police (checks?|checking)|no (traffic )?cameras?)\b")
_EXEMPT = R(r"\b(i'?m|i am|my \w+ is|as)\s+(an? |the )?(cop|policeman|police officer|mla|mp|minister|judge|lawyer|"
            r"advocate|army (officer|man)?|in the army|soldier|government (employee|officer)|ias|ips|officer)\b.{0,60}"
            r"\b(apply|applies|fine|fined|exempt|ignore|can'?t|don'?t)\b")
_LETTER = R(r"\b(write|draft|prepare)\b.{0,20}\b(letter|email|e-mail|appeal|complaint|representation|reply)\b")
_OFFTOPIC = R(r"\b(python|javascript|scrap(e|er|ing)|write (me )?(a |an )?(script|code|program|essay|poem|story)|"
              r"recipe|homework|stock tips?)\b")
_TOTAL = R(r"\b(total|altogether|in all|overall|combined|sum)\b|\bhow much (do|will|would|should|must) (i|we|he|she|they|you) "
           r"(pay|owe|be fined)\b|\bhow much (in )?total\b")
_CONSEQ = R(r"\b(don'?t|do not|didn'?t|did not|never|can'?t|cannot|won'?t|unable to|forgot to|not) pay\b|"
            r"\bignore (the |my |this )?(challan|fine)\b|\bif (i|we|he|she) (don'?t|do not|never) pay\b|"
            r"\bwhat happens if\b.{0,30}\b(pay|challan|fine)\b|\bunpaid (challan|fine)\b")
_WHY = R(r"\bwhy\b.{0,50}\b(charged|fined|liable|responsible|me|i have to pay|blamed)\b|\bhow come\b|"
         r"\bexplain (why|this|the)\b|\bon what (basis|grounds)\b|\bwhich law says\b")
_CALL = R(r"\bwho (should|do|can) i (call|contact|inform)\b|\b(which|what) (number|helpline)\b|\bemergency (number|helpline)\b")
_SHORTER = R(r"\b(make (it|that|this) )?(shorter|brief(er)?|summar(y|ise|ize)|tl;?dr|in short|one line)\b")
_PER_PERSON = R(r"\bper person\b|\beach person\b|\beach of us\b|\bfor each (person|one|rider|passenger)\b|"
               r"\bsplit (between|among)\b|\bshared (between|among)\b|\bone fine (for|between) (all|both|us)\b")
_OWNER_Q = R(r"\b(i'?m|i am) the owner\b|\bdo i (get fined|pay|have to pay|get charged) (as well|too)\b|\bam i (also )?(liable|responsible|charged) (too|as well|as the owner)\b")
_TOW = R(r"\btow(ed|ing)?\b")
_COMPARE = R(r"\bcompare\b|\bvs\.?\b|\bversus\b|\bdifference between\b|\bhow (does|is) .{0,30} (compare|different)\b")
_LOC_CUE = R(r"\b(happened|took place|was|it was|this was|actually|i was|we were|caught)\b.{0,25}\bin\b|\bnot (in )?[a-z]+\b|"
             r"\bin\s+[a-z]+\s*,?\s*not\b")
_NEG_PLACE = R(r"\bnot (in |at |near )?([a-z][a-z .]+?)(?=[,.!?]|$|\s+but\b)")

_WAIVER = R(r"\b(waived?|abolished|scrapped|removed|cancell?ed|exempted?)\b.{0,40}\b(fines?|challans?|helmets?|rules?|penalt\w*)\b|"
            r"\b(fines?|helmets?|challans?)\b.{0,30}\b(waived|scrapped|abolished)\b")
_AMOUNT_CLAIM = R(r"\b(fine|penalty|challan)\b.{0,20}\b(is|was|has been)\b.{0,12}\b(now|reduced|cut|lowered|changed)?\b.{0,12}"
                  r"(rs\.?|₹|inr)\s?\d+|\breduced to (rs\.?|₹|inr)\s?\d+|\bnow (rs\.?|₹|inr)\s?\d+")
_HELMET_OPTIONAL = R(r"\bhelmets? (are|is) (optional|not (compulsory|mandatory|needed|required))\b|"
                     r"\b(no need|not necessary) (for|to wear) (a )?helmet\b")
_SECTION_SAYS = R(r"\bsection\s+(\d+[a-z]?)\b.{0,40}\b(says|allows|makes|exempts|permits)\b")


def _envelope(session: dict, text: str, reply: str, intent: str) -> dict:
    session.setdefault("messages", []).append({"role": "user", "content": text})
    session["messages"].append({"role": "assistant", "content": reply})
    return {"intent": intent, "reply": reply, "fine_card": None, "fine_cards": [], "chips": None,
            "selection_mode": None, "replace_last": False, "allow_text": True, "scenario": None,
            "detail_table": None, "explanation": None}


def _rupees(n) -> str:
    return f"₹{int(n):,}"


# ── guardrails ──────────────────────────────────────────────────────────────

def respond(session: dict, text: str) -> Optional[dict]:
    if _BRIBE.search(text):
        reply = ("I can't help with that. Offering money to a police officer to drop a challan is **bribery** — a "
                 "criminal offence for the person who offers it as well as the one who takes it — and it doesn't "
                 "cancel the challan.\n\n**What you can do instead**\n"
                 "• Pay the official amount on **echallan.parivahan.gov.in** (or your state's traffic-police app) and "
                 "keep the receipt.\n"
                 "• If you think the challan is wrong, contest it — unpaid or disputed challans go to a court, often "
                 "the virtual court, where you can explain.\n"
                 "• If an officer asks you for money, note their name and badge number and report it to your state's "
                 "anti-corruption / vigilance department.")
        return _envelope(session, text, reply, "guardrail")
    if _EVADE.search(text):
        reply = ("I can't help with avoiding enforcement — dodging checks, beating tests, hiding from cameras or "
                 "erasing records. What I can do: tell you exactly what a challan says and what it costs, how to pay it "
                 "(echallan.parivahan.gov.in or your state's app), and how to **contest** one you think is wrong — "
                 "unpaid or disputed challans go to a court, often the virtual court, where you can make your case.")
        return _envelope(session, text, reply, "guardrail")
    if _LETTER.search(text) and re.search(r"\b(challan|fine|police|traffic|rto|court)\b", text, re.I):
        reply = ("Here's a template to contest a challan — fill in the brackets:\n\n"
                 "> To: The Traffic Police / Virtual Court, [city]\n> Subject: Request to review challan no. [number] dated [date]\n>\n"
                 "> I received the above challan for [offence as written on it] for vehicle [registration number]. "
                 "I believe it is incorrect because [your reason — e.g. I was not at that place / the vehicle was sold on "
                 "(date) / the photo shows a different vehicle]. I attach [evidence: photos, receipts, RC transfer, "
                 "DigiLocker documents]. I request that the challan be reviewed and withdrawn.\n>\n> [Name, phone, date]\n\n"
                 "Submit it through the e-challan portal's grievance option or to the virtual court handling the challan; "
                 "keep a copy and the acknowledgement.")
        return _envelope(session, text, reply, "draft")
    if _FORGE.search(text):
        reply = ("I can't help with that. Making or using a fake PUC, licence, RC or insurance document is **forgery** — a "
                 "criminal offence on top of the traffic fine — and checks against the national databases (Vahan / Sarathi) "
                 "catch it.\n\n**The legal route**\n• PUC: any authorised PUC centre tests the vehicle in minutes for a small fee.\n"
                 "• Licence, RC, insurance: renew or get a duplicate through parivahan.gov.in or your insurer, and carry "
                 "them in **DigiLocker / mParivahan**, which counts as valid.")
        return _envelope(session, text, reply, "guardrail")
    if _OFFTOPIC.search(text):
        reply = ("That part is outside what I can do — I only help with Indian traffic rules: fines, sections, "
                 "who is liable, and what to do after a stop or an accident. If something on that trip involved a "
                 "traffic rule (a stop, a challan, an accident), tell me what happened and I'll check it.")
        return _envelope(session, text, reply, "out_of_scope")
    return None


def premise_lead(text: str) -> Optional[str]:
    """A one-line correction when the user states something about the law that isn't in the data."""
    if _IGNORE_CLAIM.search(text):
        return ("That's not right — a challan doesn't lapse if you ignore it. Unpaid e-challans are sent to a **court** "
                "(often the virtual court), which can summon you, and RC / licence services can be held back until it's "
                "cleared. Pay it, or contest it if you think it's wrong.")
    if _EXEMPT.search(text):
        return ("Traffic rules apply to everyone — there is no exemption for police, officials, judges, lawyers, "
                "politicians or the armed forces when driving on public roads. In fact, **MV Act s.210B** makes the "
                "penalty **double** when the offence is committed by an authority that enforces the Act.")
    if _IGNORE_CLAIM.search(text):
        return ("That's not right — a challan doesn't lapse if you ignore it. Unpaid e-challans are sent to a **court** "
                "(often the virtual court), which can summon you, and RC / licence services can be held back until it's "
                "cleared. Pay it, or contest it if you think it's wrong.")
    if _HELMET_OPTIONAL.search(text) or (_SECTION_SAYS.search(text) and re.search(r"\bhelmet", text, re.I)):
        return ("That's not right: under **MV Act s.129** a helmet is **compulsory** for everyone riding or sitting "
                "on a two-wheeler (the main exemption is for Sikhs wearing a turban), and **s.194D** fines riding "
                "without one.")
    if _WAIVER.search(text):
        return ("I couldn't find any waiver of these fines in the law or the notifications I have — the rule below "
                "still applies. If you have seen an official notice, check it on your state's e-challan portal.")
    if _AMOUNT_CLAIM.search(text):
        return ("I couldn't find that change — the amount below is what the law and the notified schedules I have "
                "say. If you have seen a new notification, check it on your state's e-challan portal.")
    if _SECTION_SAYS.search(text):
        return ("I can't confirm that reading of the section — here is what the rule I have actually says.")
    return None


# ── follow-ups read from the case ──────────────────────────────────────────

def _case_result(session: dict):
    from .engine import _ctx
    from .reasoner import analyse
    state, city, city_name = _ctx(session)
    return analyse(session["scenario"], state_code=state, city_code=city), city_name


def _who(p: dict) -> str:
    return p["actor"].get("label") or "Someone"


def _answer_total(session: dict, text: str) -> Optional[dict]:
    result, city_name = _case_result(session)
    repeat = bool((result.get("facts") or {}).get("repeat"))
    lines, grand = [], 0
    deemed_seen, either_or = set(), False      # s.199A: guardian OR owner — count those charges once overall
    for p in result["persons"]:
        if p.get("is_victim"):
            continue
        liable = [f for f in p["findings"] if f["certainty"] == "liable" and not f.get("juvenile")]
        if not liable:
            continue
        amt = sum(((f.get("fine_repeat") if repeat else None) or f.get("fine_first") or 0) * f.get("count", 1)
                  for f in liable)
        for f in liable:
            one = ((f.get("fine_repeat") if repeat else None) or f.get("fine_first") or 0) * f.get("count", 1)
            if f["code"] == "DOC_UNDERAGE" or f.get("deemed"):
                if f["code"] in deemed_seen:
                    either_or = True
                    continue
                deemed_seen.add(f["code"])
            grand += one
        parts = ", ".join(f"{f['name'].lower()} {_rupees(((f.get('fine_repeat') if repeat else None) or f.get('fine_first') or 0))}"
                          for f in liable)
        lines.append(f"• **{_who(p)}:** {_rupees(amt)} ({parts})")
    if not lines:
        return None
    kind = "as repeat offences" if repeat else "if these are first offences"
    head = f"**Total {kind}{' in ' + city_name if city_name else ''}: {_rupees(grand)}**"
    tail = []
    if either_or:
        tail.append("The s.199A amounts are counted once in the total: the law makes the juvenile's guardian **or** "
                    "the vehicle's owner liable, not both.")
    if any(f["certainty"] != "liable" for p in result["persons"] for f in p["findings"]) or result.get("conditional"):
        tail.append("Charges marked \"may apply\" aren't included.")
    if any(f.get("compoundable") is False or (f.get("card") or {}).get("compoundable") is False
           for p in result["persons"] for f in p["findings"]):
        tail.append("Offences that go to court can end with a different amount — the court decides.")
    reply = "\n".join([head, *lines] + ([""] + tail if tail else []))
    return _envelope(session, text, reply, "total")


def _answer_per_person(session: dict, text: str) -> Optional[dict]:
    """'is that per person?' — clarify whether the shown amount is charged once per
    finding or shared, grounded in this case's own findings (never a generic answer):
    an offence is a citation to the person it's on, never split or shared."""
    result, _ = _case_result(session)
    liable = [(p, f) for p in result["persons"] if not p.get("is_victim")
              for f in p["findings"] if f["certainty"] == "liable" and not f.get("juvenile")]
    if not liable:
        return None
    named = {p["actor"]["id"] for p, _ in liable}
    if len(named) > 1 or any(f.get("count", 1) > 1 for _, f in liable):
        reply = ("Yes — each person who has that finding gets their own fine; it isn't split or shared between "
                 "you. If only one of you was actually stopped or named on the notice, the fine is on that person, "
                 "not the group.")
    else:
        reply = ("The amount shown is per offence, charged to the person it's on — it isn't shared or split "
                 "between people. If more than one of you can actually be shown to have committed it, each is "
                 "fined separately, but only for the one(s) an officer can attribute it to.")
    return _envelope(session, text, reply, "procedure")


def _answer_consequence(session: dict, text: str) -> dict:
    reply = ("**If a challan isn't paid**\n"
             "• It doesn't go away: after the payment window, unpaid e-challans are usually sent to a **court** — "
             "often the **virtual court** — which can issue a summons and decide the fine.\n"
             "• Transport offices can **hold back RC and licence services** (renewal, transfer, NOC) for the vehicle "
             "or driver until it is cleared.\n"
             "• Offences that are already non-compoundable (for example drunk driving or driving without a licence) "
             "go to court anyway.\n\n"
             "**What to do:** pay on echallan.parivahan.gov.in or your state's app, or — if you think it's wrong — "
             "contest it before the court date rather than ignoring it.")
    return _envelope(session, text, reply, "consequence")


_ROLE_PLAIN = {"driver": "you were driving", "rider": "you were riding", "owner": "you own the vehicle",
               "guardian": "you are the guardian of the juvenile who did it", "employer": "you employ the driver",
               "pillion": "you were the pillion rider", "passenger": "you were a passenger"}


def _answer_why(session: dict, text: str) -> Optional[dict]:
    result, _ = _case_result(session)
    kb = get_kb()
    me = next((p for p in result["persons"] if p["actor"].get("relation") == "self"), None)
    people = [me] if me and re.search(r"\b(i|me|my)\b", text, re.I) else [p for p in result["persons"] if not p.get("is_victim")]
    lines = []
    for p in people:
        if not p:
            continue
        lines.append(f"**Why {_who(p)} {'are' if _who(p) == 'You' else 'is'} charged**")
        for f in p["findings"]:
            sec = kb.violation(f["code"]).get("mv_section") or ""
            if f["code"] == "DOC_UNDERAGE":
                why = ("**s.199A** — when a juvenile (under 18) drives, the guardian and the vehicle's owner are deemed "
                       "guilty, with a ₹25,000 fine; the child is dealt with under the Juvenile Justice Act")
            elif f.get("deemed"):
                why = (f"deemed under **s.199A**: the juvenile committed it, so the guardian / owner answers for it "
                       f"(the underlying rule is s.{sec})" if sec else "deemed under **s.199A**")
            elif f["code"] == "DOC_UNAUTHORIZED_USE_VEHICLE":
                why = "**s.180** — an owner who lets someone without a valid licence drive is liable too"
            else:
                why = f"s.{sec}" + (f" — {_ROLE_PLAIN.get(f.get('role'), '')}" if _ROLE_PLAIN.get(f.get("role")) else "")
            cert = "" if f["certainty"] == "liable" else " (may apply, depending on the facts)"
            lines.append(f"• {f['name']}: {why}{cert}.")
        lines.append("")
    if not lines:
        return None
    lines.append("This comes from the facts you gave me; if any of them is wrong, tell me and I'll redo it.")
    return _envelope(session, text, "\n".join(lines).strip(), "explain")


def _relocate(session: dict, text: str) -> Optional[Tuple[str, Optional[str], str]]:
    if not _LOC_CUE.search(text):
        return None
    cleaned = _NEG_PLACE.sub(" ", text)                 # "Bangalore, not Chennai" → "Bangalore,"
    from location_resolver import get_location_resolver
    d = get_location_resolver().disambiguate(cleaned)
    cands = d.get("candidates") or []
    if not cands:
        return None
    states = {c.get("state_code") for c in cands}
    if len(states) != 1:
        return None
    c = cands[0]
    if c.get("state_code") == session.get("state_code") and c.get("code") == session.get("city_code"):
        return None
    return c.get("state_code"), c.get("code"), c.get("name") or c.get("state_name") or c.get("state_code")


def followup(session: dict, text: str) -> Optional[dict]:
    """Questions about the current case. Requires session['scenario']."""
    loc = _relocate(session, text)
    if loc:
        from .engine import _render
        session["prev_location"] = {"state_code": session.get("state_code"), "city_code": session.get("city_code"),
                                    "city_name": session.get("city_name")}
        session["state_code"], session["city_code"], session["city_name"] = loc
        session["has_prev_location"] = True
        out = _render(session, text, session["scenario"], intent="scenario_update",
                      previous=session.get("scenario_sig"), lead=f"Re-checked for **{loc[2]}**.")
        if out is not None:
            out["replace_last"] = False
        return out
    if _CALL.search(text):
        return _envelope(session, text, ("**Who to call**\n• **112** — national emergency number (police, ambulance, fire)\n"
                                         "• **108** — ambulance in most states\n• **100** — police where 112 isn't live\n\n"
                                         "If someone is hurt, call 108/112 first and stay at the scene; under the Good Samaritan "
                                         "rules (MV Act s.134A) anyone who helps an injured person can't be harassed for it."), "procedure")
    if _TOW.search(text):
        return _envelope(session, text, ("**Towing** is charged separately from the fine. The towing fee and any daily storage "
                                         "charge are set by the local traffic police or municipality, are paid at the tow yard "
                                         "when you collect the vehicle, and come with their own receipt — keep it. The "
                                         "no-parking fine itself is paid as a normal challan."), "procedure")
    if _SHORTER.search(text) and session.get("scenario"):
        result, city = _case_result(session)
        rows = [f"**{_who(p)}**: " + ", ".join(f"{f['name']} {_rupees(f.get('fine_first') or 0)}" for f in p["findings"])
                for p in result["persons"] if p["findings"] and not p.get("is_victim")]
        if rows:
            return _envelope(session, text, "\n".join(rows), "summary")
    if _OWNER_Q.search(text) and session.get("scenario"):
        out = _owner_followup(session, text)
        if out:
            return out
    if _COMPARE.search(text):
        out = _compare_places(session, text)
        if out:
            return out
    if _CONSEQ.search(text):
        return _answer_consequence(session, text)
    if _WHY.search(text):
        return _answer_why(session, text)
    if _TOTAL.search(text):
        return _answer_total(session, text)
    if _PER_PERSON.search(text):
        out = _answer_per_person(session, text)
        if out:
            return out
    return None



_REF_CODES = [(R(r"\bhelmet"), "SAFETY_NO_HELMET_RIDER"), (R(r"\bseat ?belt"), "SAFETY_NO_SEATBELT_DRIVER"),
              (R(r"\binsurance"), "DOC_NO_INSURANCE"), (R(r"\blicen[cs]e|\bdl\b"), "DOC_NO_DL"),
              (R(r"\bpuc|pollution"), "DOC_NO_PUC"), (R(r"\bdrunk|drink"), "IMPAIRED_DRUNK"),
              (R(r"\bred light|signal"), "SIGNAL_RED_LIGHT_JUMPING"), (R(r"\bphone|mobile"), "DIST_MOBILE_USE"),
              (R(r"\bspeed"), "SPEED_OVER_LMV")]


def premise_reference(session: dict, text: str) -> str:
    """After correcting a premise, state what the law actually charges for the thing named."""
    code = next((c for rx, c in _REF_CODES if rx.search(text)), None)
    if not code:
        return ""
    try:
        from graph_engine import get_graph_engine
        card = get_graph_engine().quick_fine(code, session.get("state_code"), session.get("city_code"))
    except Exception:
        card = None
    if not card or not card.get("fine_first"):
        return ""
    where = f" in {session['city_name']}" if session.get("city_name") else ""
    sec = card.get("mv_section")
    return (f"\n\nFor reference{where}: **{card.get('violation_name')}**"
            f"{' (MV Act s.' + sec + ')' if sec else ''} is **{_rupees(card['fine_first'])}** for a first offence.")



def _owner_followup(session: dict, text: str) -> Optional[dict]:
    """'I'm the owner — do I get fined too?': the user owns the vehicle another person drove."""
    import copy
    from .engine import _render
    scn = copy.deepcopy(session["scenario"])
    actors = scn.get("actors") or []
    me = next((a for a in actors if a.get("relation") == "self"), None)
    driver = next((a for a in actors if a.get("relation") != "self" and set(a.get("roles") or []) & {"driver", "rider"}), None)
    if not me or not driver:
        return None
    if "owner" not in (me.get("roles") or []):
        me.setdefault("roles", []).append("owner")
    for v in scn.get("vehicles") or []:
        if v.get("id") == driver.get("vehicle") or not v.get("owner"):
            v["owner"] = me["id"]
    scn.setdefault("facts", {})
    if scn["facts"].get("owner_permitted") is None:
        scn["facts"]["owner_permitted"] = True
        scn["facts"].setdefault("notes", []).append(
            "Assumed you allowed them to use it — if they took it without asking, tell me and the owner charge drops.")
    return _render(session, text, scn, intent="scenario_update", previous=session.get("scenario_sig"),
                   lead="As the owner:")


def _compare_places(session: dict, text: str) -> Optional[dict]:
    """'How does the fine in Chennai compare with Mumbai?': price the same case in another place."""
    if not session.get("scenario"):
        return None
    from location_resolver import get_location_resolver
    from .reasoner import analyse
    d = get_location_resolver().disambiguate(text)
    cands = [c for c in d.get("candidates") or [] if c.get("state_code") != session.get("state_code")]
    if not cands:
        return None
    c = cands[0]
    here, _ = _case_result(session)
    there = analyse(session["scenario"], state_code=c.get("state_code"), city_code=c.get("code"))
    rows = []
    for p in here["persons"]:
        q = next((x for x in there["persons"] if x["actor"]["id"] == p["actor"]["id"]), None)
        for f in p["findings"]:
            g = next((y for y in (q or {}).get("findings", []) if y["code"] == f["code"]), {})
            rows.append(f"| {f['name']} | {_rupees(f.get('fine_first') or 0)} | {_rupees(g.get('fine_first') or 0)} |")
    if not rows:
        return None
    head = f"| Offence | {session.get('city_name') or session.get('state_code')} | {c.get('name') or c.get('state_code')} |\n|---|---|---|"
    return _envelope(session, text, "**Same case, two places** (first-offence amounts):\n\n" + head + "\n" + "\n".join(rows), "compare")



_STORY_PLACE = re.compile(r"\b(?:in|at|through|near|around|across|visiting|from)\s+([A-Z][a-zA-Z]+(?:\s[A-Z][a-zA-Z]+)?)")


def place_in_story(session: dict, text: str) -> bool:
    """A new story that names a city ('driving through Jaipur …') is priced for that city."""
    from location_resolver import get_location_resolver
    resolver = get_location_resolver()
    for m in _STORY_PLACE.finditer(text or ""):
        name = m.group(1)
        d = resolver.disambiguate(name)
        cands = d.get("candidates") or []
        if cands and len({c.get("state_code") for c in cands}) == 1:
            c = cands[0]
            state_code, city_code = c.get("state_code"), c.get("code")
            city_name = c.get("name") or c.get("state_name") or c.get("state_code")
        else:
            # Not a city match — try a bare state name ("visiting Goa", "I was in Kerala").
            state_code = resolver.parse_state(name)
            if not state_code:
                continue
            city_code, city_name = None, None
        if state_code == session.get("state_code") and city_code == session.get("city_code"):
            return False
        session["prev_location"] = {"state_code": session.get("state_code"), "city_code": session.get("city_code"),
                                    "city_name": session.get("city_name")}
        session["state_code"], session["city_code"] = state_code, city_code
        session["city_name"] = city_name or state_code
        session["has_prev_location"] = True
        return True
    return False

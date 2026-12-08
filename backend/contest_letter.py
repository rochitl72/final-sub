"""Contest-letter generation for DriveLegal's Case Builder.

Design intent (see claude/task-b-execution-plan.md, Item 3 for the full
rationale): this is a government-facing legal tool, so the letter is built
entirely server-side from data this backend has already computed and
verified for the citizen's own session (`session["last_fine_card"]`, the
same `graph_engine.quick_fine()` output FineCard.tsx renders) and from the
violation KB (`graph_engine.get_violation()`). It never trusts fine
amounts, section numbers, or verify_status supplied by the client — only
citizen-identity details (name, vehicle number, challan number/date,
address) and which grounds they are asserting are taken from the request.

This explicitly is NOT legal advice and does not predict an outcome: the
letter is framed throughout as the citizen's own representation of facts
they assert, for them to review (and have reviewed by a lawyer if they
wish) before submitting it anywhere. See `_LEGAL_DISCLAIMER` below, which
is always appended verbatim.
"""

from __future__ import annotations

from datetime import date
from typing import Optional


# ── Contest-grounds catalog ───────────────────────────────────────────────
# Each ground is a *factual claim the citizen is asserting*, never a legal
# conclusion we are asserting for them. `auto_if` (when present) is a hint
# for the frontend to pre-suggest a ground based on data already on the fine
# card (e.g. only suggest "amount differs from the notified figure" when our
# own data is unverified) — it never forces a ground to be included; the
# citizen must still pick it.
CONTEST_GROUNDS = [
    {
        "id": "not_driver",
        "label": "I was not the driver / rider at the time",
        "text": ("I was not driving/riding the vehicle described above at the date and time stated "
                 "in the notice."),
    },
    {
        "id": "vehicle_misidentified",
        "label": "The vehicle or registration number was misread",
        "text": ("The vehicle registration number recorded in the notice does not match my vehicle, "
                 "or has been misread/misrecorded."),
    },
    {
        "id": "valid_documents",
        "label": "I held valid documents at the time",
        "text": ("I held a valid driving licence, registration certificate, insurance, and pollution "
                  "certificate (as applicable) for this vehicle at the time stated, and can produce "
                  "these on request."),
    },
    {
        "id": "signage_unclear",
        "label": "Signage / markings were not clearly visible",
        "text": ("The traffic sign, lane marking, or restriction said to have been violated was not "
                  "clearly visible or was not properly placed at the location at the relevant time."),
    },
    {
        "id": "amount_mismatch",
        "label": "The fine amount differs from the officially notified amount",
        "text": ("The fine amount stated in the notice differs from the amount notified under the "
                  "Motor Vehicles Act / the applicable state schedule for this offence."),
        "auto_if": "unverified",
    },
    {
        "id": "procedural_lapse",
        "label": "A required procedure was not followed",
        "text": ("The notice does not include, or I was not given, information I understand is "
                  "required to be provided with a traffic notice (such as the specific provision "
                  "cited, evidence of the alleged offence, or the officer's identification)."),
    },
    {
        "id": "other",
        "label": "Other reason (describe below)",
        "text": None,   # filled from citizen's free text
    },
]

_GROUNDS_BY_ID = {g["id"]: g for g in CONTEST_GROUNDS}

_LEGAL_DISCLAIMER = (
    "This letter is a draft representation generated from the information you provided and from "
    "DriveLegal's reference data on this offence. It states facts you are asserting — it is not a "
    "guarantee that your case will succeed, and DriveLegal is not a law firm and does not provide "
    "legal advice. Review it carefully, correct anything that is not accurate, and consider having "
    "it checked by a lawyer before you submit it. Submit it only through the process named on your "
    "actual notice (the traffic authority's portal, the address on the notice, or in person at the "
    "stated office/court)."
)


def grounds_catalog(verify_status: Optional[str] = None) -> list[dict]:
    """Full grounds list for the frontend, each flagged `suggested: bool`
    based on this session's own fine-card data (never decided by the client)."""
    out = []
    for g in CONTEST_GROUNDS:
        suggested = bool(g.get("auto_if")) and g["auto_if"] == verify_status
        out.append({"id": g["id"], "label": g["label"], "suggested": suggested})
    return out


class ContestLetterError(ValueError):
    pass


def build_contest_letter(
    *,
    fine_card: dict,
    violation: Optional[dict],
    ground_ids: list[str],
    other_text: Optional[str] = None,
    citizen_name: Optional[str] = None,
    vehicle_number: Optional[str] = None,
    challan_number: Optional[str] = None,
    challan_date: Optional[str] = None,
    address: Optional[str] = None,
) -> dict:
    """Build the letter text plus structured metadata the frontend needs
    (e.g. whether to show the non-compoundable warning). Raises
    ContestLetterError for a request the backend can't safely act on
    (no fine card yet, or no recognised ground picked)."""
    if not fine_card:
        raise ContestLetterError("No fine has been computed for this session yet.")
    if not ground_ids:
        raise ContestLetterError("Pick at least one reason for contesting this fine.")

    unknown = [g for g in ground_ids if g not in _GROUNDS_BY_ID]
    if unknown:
        raise ContestLetterError(f"Unrecognised ground(s): {', '.join(unknown)}")
    if "other" in ground_ids and not (other_text or "").strip():
        raise ContestLetterError("Describe the 'other' reason before generating the letter.")

    violation_name = fine_card.get("violation_name") or (violation or {}).get("name") or fine_card.get("violation_code")
    section = fine_card.get("mv_section") or (violation or {}).get("mv_section")
    compoundable = fine_card.get("compoundable")
    if compoundable is None and violation is not None:
        compoundable = violation.get("compoundable")

    ground_lines = []
    for i, gid in enumerate(ground_ids, start=1):
        g = _GROUNDS_BY_ID[gid]
        text = g["text"] if gid != "other" else (other_text or "").strip()
        ground_lines.append(f"{i}. {text}")

    today = date.today().strftime("%d %B %Y")
    recipient = "The Traffic Authority / Issuing Officer"
    salutation = "Sir/Madam,"

    header_lines = [today, "", recipient, "", salutation, ""]

    subject = f"Subject: Representation against traffic notice{f' — Challan No. {challan_number}' if challan_number else ''}"

    body_lines = [subject, ""]
    body_lines.append(
        f"I am writing in connection with a traffic notice issued to me"
        f"{f' (Challan No. {challan_number})' if challan_number else ''}"
        f"{f' dated {challan_date}' if challan_date else ''} "
        f"for the offence of \"{violation_name}\""
        f"{f' under MV Act Section {section}' if section else ''}"
        f"{f', concerning vehicle {vehicle_number}' if vehicle_number else ''}."
    )
    body_lines.append("")
    body_lines.append("I would like to bring the following to your attention:")
    body_lines.append("")
    body_lines.extend(ground_lines)
    body_lines.append("")
    body_lines.append(
        "I request that this notice be reviewed in light of the above, and that it be set aside or "
        "amended as appropriate. I am willing to provide supporting documents or clarification if required."
    )

    non_compoundable_note = None
    if compoundable is False:
        non_compoundable_note = (
            "This offence is recorded as non-compoundable in DriveLegal's reference data, which "
            "usually means it cannot be settled by paying a fine directly to the officer and must be "
            "contested (or paid) through the court process named on your notice. This letter can still "
            "be used as the basis of your submission to that court, but check the exact procedure on "
            "your notice."
        )
        body_lines.append("")
        body_lines.append(non_compoundable_note)

    closing_lines = ["", "Yours faithfully,", "", citizen_name or "[Your name]"]
    if address:
        closing_lines.append(address)
    if vehicle_number:
        closing_lines.append(f"Vehicle Registration: {vehicle_number}")

    letter = "\n".join(header_lines + body_lines + closing_lines + ["", "—", _LEGAL_DISCLAIMER])

    return {
        "letter_text": letter,
        "violation_code": fine_card.get("violation_code"),
        "violation_name": violation_name,
        "compoundable": compoundable,
        "non_compoundable_warning": non_compoundable_note,
        "grounds_used": ground_ids,
        "disclaimer": _LEGAL_DISCLAIMER,
    }

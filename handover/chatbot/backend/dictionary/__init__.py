"""
DriveLegal v4 schema dictionary: compiled vocabulary + atom detection.

    from dictionary import atoms_in, modality_of
    atoms_in("I didn't wear a helmet")        -> {"no_helmet"}
    modality_of("what if it was a truck?")    -> "hypothetical"
"""
from __future__ import annotations

import functools
import re
from typing import Dict, Set

from .patterns import ATOMS, PATTERNS
from .vocab import MODALITY, NEG, PREDS, TERMS


def _alt(parts) -> re.Pattern:
    return re.compile(r"(?:(?<![\w])(?:" + "|".join(parts) + r")(?![\w]))", re.I)


@functools.lru_cache(maxsize=1)
def _compiled():
    neg = _alt(NEG)
    terms = {k: _alt(v) for k, v in TERMS.items()}
    preds = {k: _alt(v) for k, v in PREDS.items()}
    mods = {k: re.compile("|".join(v), re.I) for k, v in MODALITY.items()}
    return neg, terms, preds, mods


def terms_in(clause: str) -> Set[str]:
    _, terms, _, _ = _compiled()
    return {k for k, rx in terms.items() if rx.search(clause)}


def preds_in(clause: str) -> Set[str]:
    _, _, preds, _ = _compiled()
    return {k for k, rx in preds.items() if rx.search(clause)}


def negated(clause: str) -> bool:
    neg, _, _, _ = _compiled()
    return bool(neg.search(clause))


def atoms_in(clause: str) -> Set[str]:
    """Atoms that hold inside one clause."""
    t, p, n = terms_in(clause), preds_in(clause), negated(clause)
    out = set()
    for name, a in ATOMS.items():
        if a["term"] and a["term"] not in t:
            continue
        if a["pred"] and a["pred"] not in p:
            continue
        if a["neg"] is True and not n:
            continue
        if a["neg"] is False and n:
            continue
        if not a["term"] and not a["pred"]:
            continue
        out.add(name)
    return out


def modality_of(clause: str) -> str:
    _, _, _, mods = _compiled()
    for m in ("hypothetical", "reported", "denied", "question"):
        if mods[m].search(clause):
            return m
    return "happened"


def patterns_using(atom: str) -> Dict[str, dict]:
    return {c: p for c, p in PATTERNS.items() if atom in p["all"]}

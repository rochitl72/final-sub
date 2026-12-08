#!/usr/bin/env python3
"""
graph_engine.py — DriveLegal In-Memory Graph Engine  (v3)
==========================================================
Loads drivelegal_graph.json (v3, fully enriched) and provides
a fast traversal API for the conversational chatbot.

New in v3:
  - 782 district nodes (RTO codes, helplines, state links)
  - Enriched city nodes (enforcement, city rules, 2025 fines, hotspots)
  - Enriched violation nodes (keywords, consequence, misconception)
  - 48 named road points in spatial index
  - Enriched road_class nodes (speed limits, key rules)

API:
  engine = get_graph_engine()

  engine.nearest_city(lat, lng, n=3)
  engine.nearest_corridors(lat, lng, n=5)
  engine.nearest_road_points(lat, lng, n=3)

  engine.get_violation_context(road_bucket, vehicle_codes, state_code, limit)
  engine.get_fine(violation_code, state_code, city_code, vehicle_class)
  engine.subgraph_for_llm(road_bucket, state_code, city_code, vehicle_codes, limit)

  engine.get_state(code) / get_city(code) / get_district(code)
  engine.get_violation(code) / get_vehicle(code) / get_road_class(code)

  engine.match_vehicle(user_text)
  engine.get_districts_for_state(state_code)
  engine.city_enforcement_summary(city_code)
"""

import json
import math
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

_HERE       = Path(__file__).parent
from config.db import GRAPH_JSON as _GRAPH_PATH, LAW_DB as _DB_PATH

_engine_instance = None
_lock = threading.Lock()


def get_graph_engine() -> "GraphEngine":
    global _engine_instance
    if _engine_instance is None:
        with _lock:
            if _engine_instance is None:
                _engine_instance = GraphEngine()
    return _engine_instance


# ── Vehicle keyword → segment mapping ────────────────────────────────────────
VEHICLE_KEYWORDS = {
    "bike": "two_wheeler",       "motorcycle": "two_wheeler",
    "scooter": "two_wheeler",    "moped": "two_wheeler",
    "two wheeler": "two_wheeler","two-wheeler": "two_wheeler",
    "motorbike": "two_wheeler",  "electric bike": "two_wheeler",
    "ev bike": "two_wheeler",    "scooty": "two_wheeler",
    "auto": "three_wheeler",     "auto rickshaw": "three_wheeler",
    "rickshaw": "three_wheeler", "e-rickshaw": "three_wheeler",
    "e rickshaw": "three_wheeler","tuk tuk": "three_wheeler",
    "car": "four_wheeler",       "sedan": "four_wheeler",
    "suv": "four_wheeler",       "hatchback": "four_wheeler",
    "taxi": "four_wheeler",      "cab": "four_wheeler",
    "ev car": "four_wheeler",    "electric car": "four_wheeler",
    "jeep": "four_wheeler",      "mpv": "four_wheeler",
    "truck": "heavy_vehicle",    "lorry": "heavy_vehicle",
    "bus": "four_wheeler_plus",  "mini bus": "four_wheeler_plus",
    "minibus": "four_wheeler_plus",
    "tractor": "special",        "ambulance": "emergency",
}

SEGMENT_FINE_CLASS = {
    "two_wheeler":      "2W",
    "three_wheeler":    "3W_PASS",
    "four_wheeler":     "LMV",
    "four_wheeler_plus":"HPV",
    "heavy_vehicle":    "HGV",
    "special":          "TRACTOR",
    "emergency":        "LMV_TR",
}

SEGMENT_LABEL = {
    "two_wheeler":       "Bike / Scooter",
    "three_wheeler":     "Auto-rickshaw",
    "four_wheeler":      "Car / SUV",
    "four_wheeler_plus": "Bus / Minibus",
    "heavy_vehicle":     "Truck / LCV",
    "special":           "Tractor / Special",
    "emergency":         "Emergency",
}

# Curated state aliases (in addition to the auto-generated code/name lookups).
_STATE_ALIAS_SEED = {
    "TN": ("madras",),
    "KA": ("karnatak", "mysore state"),
    "MH": ("maharastra", "bombay state"),
    "WB": ("bengal", "west bengal"),
    "AP": ("andhra",),
    "TS": ("telangana", "telengana"),
    "OD": ("orissa",),
    "UK": ("uttaranchal",),
    "JK": ("kashmir", "jammu", "j&k"),
    "DL": ("delhi", "new delhi", "ncr"),
    "PB": ("punjab",),
    "KL": ("kerala", "keralam"),
}

# Curated city aliases (lower-cased, mapped to canonical city code).
_CITY_ALIAS_SEED = {
    "bangalore":     "BLR",
    "bengaluru":     "BLR",
    "bombay":        "MUM",
    "mumbai":        "MUM",
    "madras":        "CHN",
    "chennai":       "CHN",
    "calcutta":      "KOL",
    "kolkata":       "KOL",
    "trivandrum":    "TVM",
    "thiruvananthapuram": "TVM",
    "cochin":        "KOC",
    "kochi":         "KOC",
    "mysore":        "MYS",
    "mysuru":        "MYS",
    "benares":       "VNS",
    "varanasi":      "VNS",
    "poona":         "PUN",
    "pune":          "PUN",
}


def _norm(text: str) -> str:
    """Lower-case + collapse whitespace + strip punctuation for alias matching."""
    if not text:
        return ""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9& ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# "₹1,000" and ranges like "₹1,000–5,000" (both ends are checked).
_RUPEE_RE = re.compile(r"(?:₹|rs\.?\s?|inr\s?)\s?(\d[\d,]*)(?:\s*[–-]\s*(?:₹\s?)?(\d[\d,]*))?", re.I)


def _rupee_amounts(text: str) -> set:
    out = set()
    for a, b in _RUPEE_RE.findall(text or ""):
        for x in (a, b):
            d = x.replace(",", "")
            if d.isdigit():
                out.add(int(d))
    return out


def card_amounts(card: dict) -> set:
    """Every rupee amount a fine card legitimately carries."""
    return {int(v) for k in ("fine_first", "fine_repeat", "patch_fine_first", "patch_fine_repeat")
            if isinstance((v := card.get(k)), (int, float)) and v}


def ground_amounts(text: str, allowed: set) -> str:
    """Remove clauses of *text* that quote a ₹ amount not in *allowed*.

    Splits on sentence / clause boundaries (. ; —) and keeps clauses with no
    amounts or only allowed ones. Returns "" if nothing grounded remains.
    Kept in sync with apps/pwa/src/offline/graph.ts (groundAmounts).
    """
    if not text or not _RUPEE_RE.search(text):
        return text
    # Clauses end at "." / ";" (followed by space or end) or an em/en dash.
    clauses = re.findall(r".+?(?:[.;](?=\s|$)|\s[—–]\s|$)", text.strip())
    kept = []
    for cl in clauses:
        amts = _rupee_amounts(cl)
        if amts and not amts <= allowed:
            continue
        kept.append(cl.strip())
    out = " ".join(k for k in kept if k).strip()
    out = re.sub(r"\s*[;—–]\s*$", ".", out)          # no dangling separator
    if out and out[-1] not in ".!?)":
        out += "."
    return out


class GraphEngine:
    """
    Loads graph JSON once (~1.2 MB) and provides <3 ms traversal queries.
    """

    def __init__(self, graph_path: Optional[Path] = None):
        g = None
        if graph_path is None and _DB_PATH.exists():
            # SQLite is the source of truth (data/drivelegal.db); the JSON file is
            # a compiled artefact for the phone bundle and fallback.
            import legal_db
            print(f"[graph_engine] Loading {_DB_PATH.name} …", flush=True)
            g = legal_db.export_graph()
        path = graph_path or _GRAPH_PATH
        if g is None and not path.exists():
            raise FileNotFoundError(
                f"Graph not found: {path}\n"
                "The compiled graph is shipped with this repo at "
                "drivelegal/data/compiled/drivelegal_graph.json — re-clone or restore it."
            )
        if g is None:
            print(f"[graph_engine] Loading {path.name} …", flush=True)
            g = json.loads(path.read_text(encoding="utf-8"))

        self.nodes:   dict = g["nodes"]
        self.edges:   list = g["edges"]
        self.spatial        = g["spatial"]
        self.indexes        = g["indexes"]
        self.meta           = g["meta"]
        self.law            = g.get("law") or {}

        # Adjacency lists
        self.adj: dict = {}
        self.rev: dict = {}
        for e in self.edges:
            self.adj.setdefault(e["src"], []).append((e["rel"], e["dst"]))
            self.rev.setdefault(e["dst"], []).append((e["rel"], e["src"]))

        c = self.meta["counts"]
        print(
            f"[graph_engine] Loaded v{self.meta.get('version','?')} — "
            f"{c['nodes']} nodes  {c['edges']} edges  "
            f"{c['districts']} districts  {c['cities']} cities",
            flush=True,
        )

        self._build_name_indexes()
        self._build_speed_table()

    # ── Lookup indexes (built once at startup) ───────────────────────────────

    def _build_name_indexes(self) -> None:
        """One-time scan of self.nodes → alias dicts used by location_resolver.

        - self._states_by_code:  {"TN": state_node, ...}
        - self._state_by_alias:  {"tamil nadu": "TN", "tn": "TN", "madras": "TN", ...}
        - self._cities_by_code:  {"BLR": city_node, ...}
        - self._city_by_alias:   {"bengaluru": [("BLR","KA")], "hyderabad": [("HYD","TS")], ...}
        - self._violations_by_keyword: {"no helmet": ["SAFETY_NO_HELMET_RIDER", ...], ...}
        """
        self._states_by_code: dict = {}
        self._state_by_alias: dict = {}
        for nid, node in self.nodes.items():
            if node.get("type") != "state":
                continue
            code = node["code"]
            self._states_by_code[code] = node
            for alias in (code, code.lower(), node.get("name", ""), node.get("capital", "")):
                a = _norm(alias)
                if a:
                    self._state_by_alias.setdefault(a, code)
            for extra in _STATE_ALIAS_SEED.get(code, ()):
                a = _norm(extra)
                if a:
                    self._state_by_alias.setdefault(a, code)

        self._cities_by_code: dict = {}
        self._city_by_alias: dict = {}

        def _add_city_alias(alias: str, code: str, state_code: str) -> None:
            a = _norm(alias)
            if not a:
                return
            bucket = self._city_by_alias.setdefault(a, [])
            entry = (code, state_code)
            if entry not in bucket:
                bucket.append(entry)

        for nid, node in self.nodes.items():
            if node.get("type") != "city":
                continue
            code = node["code"]
            state_code = node.get("state_code", "")
            self._cities_by_code[code] = node
            name = node.get("name", "")
            _add_city_alias(name, code, state_code)
            _add_city_alias(code, code, state_code)
            # "Bengaluru (Bruhat Bengaluru)" → also add "Bengaluru" alone.
            base = re.split(r"[(/]", name, maxsplit=1)[0].strip()
            if base and base != name:
                _add_city_alias(base, code, state_code)

        for alias, code in _CITY_ALIAS_SEED.items():
            node = self._cities_by_code.get(code)
            if node:
                _add_city_alias(alias, code, node.get("state_code", ""))

        # Keyword → violation inverted index (from precomputed graph index plus
        # extra single-token expansions of violation `keywords` lists).
        kw_index: dict = {
            _norm(k): list(v)
            for k, v in self.indexes.get("keyword_to_vio", {}).items()
        }
        for nid, node in self.nodes.items():
            if node.get("type") != "violation":
                continue
            vcode = node["code"]
            extras = []
            extras.extend(node.get("keywords") or [])
            if node.get("name"):
                extras.append(node["name"])
            # (common_misconception is NOT indexed: it describes other situations
            #  — "even at a red signal phone use counts" made "red signal" score
            #  for phone use.)
            for raw in extras:
                key = _norm(raw)
                if not key:
                    continue
                bucket = kw_index.setdefault(key, [])
                if vcode not in bucket:
                    bucket.append(vcode)
        self._violations_by_keyword: dict = kw_index

    def _build_speed_table(self) -> None:
        """Precompute speed-limit table per road bucket (was rebuilt every turn)."""
        speeds_by_bucket: dict = {"highway": {}, "main_road": {}, "street": {}}
        for nid, node in self.nodes.items():
            if node.get("type") != "road_class":
                continue
            bucket = node.get("bucket")
            spd = node.get("default_speed")
            if bucket in speeds_by_bucket and spd:
                speeds_by_bucket[bucket][node["name"]] = spd
        self._speeds_by_bucket: dict = speeds_by_bucket

    # ── Public accessors for the lookup indexes ──────────────────────────────

    def states_by_code(self) -> dict:
        return self._states_by_code

    def cities_by_code(self) -> dict:
        return self._cities_by_code

    def state_by_alias(self) -> dict:
        return self._state_by_alias

    def city_by_alias(self) -> dict:
        return self._city_by_alias

    def violations_by_keyword(self) -> dict:
        return self._violations_by_keyword

    def speeds_by_bucket(self, bucket: str) -> dict:
        return self._speeds_by_bucket.get(bucket, {})

    # ── Distance helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _haversine(lat1, lng1, lat2, lng2) -> float:
        R = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlng = math.radians(lng2 - lng1)
        a = (math.sin(dlat/2)**2
             + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
             * math.sin(dlng/2)**2)
        return R * 2 * math.asin(math.sqrt(min(1.0, a)))

    @staticmethod
    def _seg_dist(lat, lng, lat1, lng1, lat2, lng2) -> float:
        """Approx distance from point to segment (km)."""
        dx, dy = lat2-lat1, lng2-lng1
        if dx == 0 and dy == 0:
            return math.hypot((lat-lat1)*111, (lng-lng1)*111)
        t = max(0.0, min(1.0, ((lat-lat1)*dx + (lng-lng1)*dy) / (dx*dx + dy*dy)))
        return math.hypot((lat - lat1 - t*dx)*111, (lng - lng1 - t*dy)*111)

    # ── Spatial queries ───────────────────────────────────────────────────────

    def nearest_city(self, lat: float, lng: float, n: int = 3) -> list:
        """n closest cities (with lat/lng)."""
        results = []
        for c in self.spatial["cities"]:
            d = self._haversine(lat, lng, c["lat"], c["lng"])
            results.append({**c, "distance_km": round(d, 2)})
        results.sort(key=lambda x: x["distance_km"])
        return results[:n]

    def nearest_road_points(self, lat: float, lng: float, n: int = 3) -> list:
        """n closest named road points (toll plazas, junctions, etc.)."""
        results = []
        for rp in self.spatial.get("road_points", []):
            d = self._haversine(lat, lng, rp["lat"], rp["lng"])
            results.append({**rp, "distance_km": round(d, 2)})
        results.sort(key=lambda x: x["distance_km"])
        return results[:n]

    def nearest_corridors(self, lat: float, lng: float, n: int = 5) -> list:
        """n closest road corridors (polyline distance)."""
        results = []
        for corr in self.spatial["corridors"]:
            bb = corr.get("bbox", [])
            if bb:
                mid_lat = (bb[0]+bb[2])/2
                mid_lng = (bb[1]+bb[3])/2
                if self._haversine(lat, lng, mid_lat, mid_lng) > 500:
                    continue
            wps = corr.get("waypoints", [])
            if len(wps) < 2:
                if wps:
                    d = self._haversine(lat, lng, wps[0][0], wps[0][1])
                    results.append({**corr, "distance_km": round(d, 2)})
                continue
            min_d = min(
                self._seg_dist(lat, lng, wps[i][0], wps[i][1], wps[i+1][0], wps[i+1][1])
                for i in range(len(wps)-1)
            )
            results.append({
                "id": corr["id"], "code": corr["code"], "name": corr["name"],
                "road_class": corr["road_class"], "bucket": corr["bucket"],
                "distance_km": round(min_d, 2),
            })
        results.sort(key=lambda x: x["distance_km"])
        return results[:n]

    # ── Node getters ──────────────────────────────────────────────────────────

    def get_state(self, code: str)      -> Optional[dict]: return self.nodes.get(f"state:{code}")
    def get_city(self, code: str)       -> Optional[dict]: return self.nodes.get(f"city:{code}")
    def get_district(self, code: str)   -> Optional[dict]: return self.nodes.get(f"district:{code}")
    def get_violation(self, code: str)  -> Optional[dict]: return self.nodes.get(f"vio:{code}")
    def get_vehicle(self, code: str)    -> Optional[dict]: return self.nodes.get(f"veh:{code}")
    def get_road_class(self, code: str) -> Optional[dict]: return self.nodes.get(f"road:{code}")

    def get_districts_for_state(self, state_code: str) -> list:
        """All district nodes for a state."""
        return self.indexes.get("districts_by_state", {}).get(state_code, [])

    # ── Violation context ────────────────────────────────────────────────────

    def get_violation_context(
        self,
        road_bucket:   str,
        vehicle_codes: Optional[list] = None,
        state_code:    Optional[str]  = None,
        limit:         int = 20,
    ) -> list:
        """
        Returns up to `limit` violation nodes relevant to the road + vehicle context.
        Scored: +2 if vehicle-specific match, +1 base relevance.
        """
        bucket_vios = self.indexes["vio_by_bucket"].get(road_bucket, [])
        scored = []
        for vio_nid in bucket_vios:
            node = self.nodes.get(vio_nid)
            if not node:
                continue
            score = 1
            va = node.get("vehicle_applicability", ["ALL"])
            if vehicle_codes and va != ["ALL"]:
                if any(vc in va for vc in vehicle_codes):
                    score += 2
            elif va == ["ALL"]:
                score += 1
            scored.append((score, node))
        scored.sort(key=lambda x: -x[0])
        return [n for _, n in scored[:limit]]

    # ── Fine lookup (cascade) ─────────────────────────────────────────────────

    def get_fine(
        self,
        violation_code: str,
        state_code:     Optional[str] = None,
        city_code:      Optional[str] = None,
        vehicle_class:  Optional[str] = None,
    ) -> Optional[dict]:
        """Fine cascade: city → state → central. Returns most specific match."""
        fbi = self.indexes["fine_by_violation"].get(violation_code)
        if not fbi:
            return None

        def _pick(nids, vc=None):
            if not nids:
                return None
            if vc:
                for nid in nids:
                    n = self.nodes.get(nid, {})
                    if n.get("vehicle_class") == vc:
                        return n
            for nid in nids:
                n = self.nodes.get(nid, {})
                if n.get("vehicle_class") in (None, "", "default"):     # applies to every vehicle
                    return n
            # v3: never fall back to a row written for a different vehicle class (a
            # truck must not get the two-wheeler amount); the broader schedule answers.
            if vc:
                return None
            classes = {self.nodes.get(nid, {}).get("vehicle_class") for nid in nids}  # one class only → safe
            return self.nodes.get(nids[0]) if len(classes) == 1 else None

        levels = []
        if city_code:
            levels.append(("city", _pick(fbi.get("city", {}).get(city_code, []), vehicle_class)))
        if state_code:
            levels.append(("state", _pick(fbi.get("state", {}).get(state_code, []), vehicle_class)))
        levels.append(("central", _pick(fbi.get("central", []), vehicle_class)))
        levels = [(src, n) for src, n in levels if n]
        if not levels:
            return None

        src, node = levels[0]
        # v3 provenance precedence: an unverified local amount does not outrank a figure
        # the audit verified (or corrected) against the Act. The local figure is kept
        # as a note so the user still sees it.
        local_note = None
        switched = False
        if node.get("verify_status") == "unverified":
            sure = next(((s_, n_) for s_, n_ in levels[1:] if n_.get("verify_status") in ("verified", "corrected")), None)
            if sure:
                amt, act = node.get("first_offence"), sure[1].get("first_offence")
                vio = self.get_violation(violation_code) or {}
                place = {"city": "The city's", "state": "The state's"}.get(src, "A local")
                if not amt or not act or amt == act:
                    use_act = True                     # same figure: show it with the verified label
                elif amt > act:
                    use_act = True                     # a state can't compound above the Act's amount
                    local_note = (f"{place} own schedule lists ₹{amt:,}, above what the Act allows, so the amount "
                                  "shown is the Motor Vehicles Act figure.")
                elif vio.get("compoundable") is False:
                    use_act = True                     # non-compoundable: no state compounding amount applies
                    local_note = (f"{place} own schedule lists ₹{amt:,}, but this offence can't be compounded "
                                  "on the spot, so the court applies the Motor Vehicles Act figure.")
                else:
                    use_act = False                    # a lower state compounding amount is lawful (s.200)
                    local_note = (f"This is {place.lower()} compounding amount (unverified); the Motor Vehicles "
                                  f"Act allows up to ₹{act:,}.")
                if use_act:
                    src, node = sure
                    switched = True
        out = {**node, "fine_source": src}
        if switched:
            # the verified figure is the Act's, but the answer is still for this place
            out["state_code"] = state_code or out.get("state_code")
            out["city_code"] = city_code or out.get("city_code")
        if local_note:
            out["verify_note"] = " ".join(filter(None, [out.get("verify_note"), local_note]))
        # A city/state schedule often only restates the first-offence amount.
        # Fill repeat / imprisonment from the next broader schedule so users
        # don't see "Repeat: varies" when the MV Act does specify it.
        for field in ("repeat_offence", "imprisonment"):
            if out.get(field) in (None, "", 0):
                for broader_src, broader in levels[1:]:
                    if broader.get(field) not in (None, "", 0):
                        out[field] = broader[field]
                        out[f"{field}_source"] = broader_src
                        break
        return out

    def fine_varies_by_vehicle(self, violation_code: str,
                               state_code: Optional[str] = None,
                               city_code: Optional[str] = None) -> bool:
        """True when the applicable fine schedule has vehicle-specific rows —
        only then is it worth asking the user for their vehicle."""
        fbi = self.indexes["fine_by_violation"].get(violation_code) or {}
        nids = list(fbi.get("central", []))
        if state_code:
            nids += fbi.get("state", {}).get(state_code, [])
        if city_code:
            nids += fbi.get("city", {}).get(city_code, [])
        classes = {self.nodes.get(n, {}).get("vehicle_class") for n in nids}
        classes.discard(None)
        return len(classes) > 0

    # ── Vehicle matching ──────────────────────────────────────────────────────

    def explicit_vehicle_segment(self, text: str) -> Optional[str]:
        """Like detect_vehicle_segment, but only for a clearly owned / ridden
        vehicle ("on my car", "driving a truck") — strong enough to override
        a vehicle remembered from earlier in the conversation."""
        return self.detect_vehicle_segment(text, min_score=3)

    def detect_vehicle_segment(self, text: str, min_score: int = 1) -> Optional[str]:
        """Best guess of the USER's vehicle segment from free text, or None.

        Word-boundary matching (so "card" ≠ car, "business" ≠ bus), ignores
        vehicles that are clearly someone else's or a place ("give way to an
        ambulance", "bus stop"), and prefers possessive / riding mentions
        ("on my bike", "driving a car") over incidental ones ("a car hit me").
        """
        t = f" {text.lower()} "
        best = None
        for kw, segment in VEHICLE_KEYWORDS.items():
            if segment == "emergency":
                continue
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(kw)}s?(?![a-z0-9])", t):
                after = t[m.end():m.end() + 12]
                if kw == "bus" and re.match(r"\s*(stop|stand|lane|depot|bay)", after):
                    continue
                before = t[max(0, m.start() - 24):m.start()]
                score = 1
                if re.search(r"\b(my|our|on\s+(a|my|the)|in\s+(a|my|the)|riding|driving|drove|"
                             r"rode|was\s+on|by|his|her)\s+(own\s+)?$", before):
                    score = 3
                if re.search(r"\b(hit|by|another|other|a)\s+$", before) and "my" not in before[-6:]:
                    score = min(score, 2) if score == 3 else 1
                key = (score, -m.start())
                if best is None or key > best[0]:
                    best = (key, segment)
        return best[1] if best and best[0][0] >= min_score else None

    def match_vehicle(self, text: str) -> list:
        """Match free text → vehicle nodes."""
        text_l = text.lower().strip()
        segment = self.detect_vehicle_segment(text_l)
        if segment:
            results = [n for nid, n in self.nodes.items()
                       if n.get("type") == "vehicle" and n.get("segment") == segment]
            if results:
                return results[:5]
        # Fuzzy: check vehicle names
        results = []
        for nid, node in self.nodes.items():
            if node.get("type") == "vehicle":
                if any(w in text_l for w in node["name"].lower().split() if len(w) > 3):
                    results.append(node)
        return results[:5]

    # ── City enforcement summary ──────────────────────────────────────────────

    def city_enforcement_summary(self, city_code: str) -> str:
        """Short text about a city's enforcement and specific rules (for LLM context)."""
        ct = self.get_city(city_code)
        if not ct:
            return ""
        parts = []
        if ct.get("traffic_police"):
            parts.append(f"Traffic: {ct['traffic_police']}")
        if ct.get("has_ai_cameras") or ct.get("has_anpr"):
            cams = []
            if ct.get("has_ai_cameras"): cams.append("AI cameras")
            if ct.get("has_anpr"):       cams.append("ANPR cameras")
            parts.append("Enforcement: " + ", ".join(cams))
        if ct.get("enforcement_notes"):
            parts.append(ct["enforcement_notes"][:120])
        csr = ct.get("city_specific_rules") or {}
        if csr:
            for k, v in list(csr.items())[:3]:
                parts.append(f"City rule — {k.replace('_',' ')}: {str(v)[:80]}")
        kfe = ct.get("key_fines_2025") or {}
        if kfe:
            fine_lines = [f"{k.replace('_',' ')}=₹{v}" for k,v in list(kfe.items())[:6]]
            parts.append("City fines (2025): " + ", ".join(fine_lines))
        if ct.get("traffic_helpline"):
            parts.append(f"Traffic helpline: {ct['traffic_helpline']}")
        return "\n  ".join(parts)

    # ── LLM subgraph builder ──────────────────────────────────────────────────

    def subgraph_for_llm(
        self,
        road_bucket:   str,
        state_code:    Optional[str],
        city_code:     Optional[str],
        vehicle_codes: Optional[list] = None,
        limit:         int = 20,
    ) -> str:
        """
        Build a compact context block for the LLM system prompt.
        Includes: state, city enforcement, road type, relevant violations + fines.
        """
        parts = []

        # State
        if state_code:
            st = self.get_state(state_code)
            if st:
                mult = f"{st['multiplier']}x" if st.get("multiplier") != 1.0 else "standard"
                parts.append(f"STATE: {st['name']} ({st['code']}) — fine multiplier: {mult}")

        # City (with enforcement summary)
        if city_code:
            ct = self.get_city(city_code)
            if ct:
                parts.append(f"CITY: {ct['name']} ({ct['code']})")
                enf = self.city_enforcement_summary(city_code)
                if enf:
                    parts.append(f"  {enf}")

        # Road type
        bucket_desc = {
            "highway":   "Highway / Expressway",
            "main_road": "State/District Road",
            "street":    "Urban Street / City Road",
        }
        parts.append(f"ROAD TYPE: {bucket_desc.get(road_bucket, road_bucket)}")

        # Road class speed info (precomputed once at startup)
        rc_speeds = self._speeds_by_bucket.get(road_bucket, {})
        if rc_speeds:
            speed_line = ", ".join(f"{n}: {s} km/h" for n, s in list(rc_speeds.items())[:4])
            parts.append(f"Speed limits: {speed_line}")

        # Violations
        violations = self.get_violation_context(road_bucket, vehicle_codes, state_code, limit=limit)
        if violations:
            parts.append(f"\nRELEVANT VIOLATIONS ({road_bucket} — {len(violations)} loaded):")
            for v in violations:
                code     = v["code"]
                name     = v["name"]
                section  = v.get("mv_section") or "–"
                compound = "compoundable" if v.get("compoundable") else "NOT compoundable"
                line = f"  [{code}] {name} — §{section} — {compound}"

                if v.get("what_to_do_next"):
                    line += f"\n    → Do: {v['what_to_do_next']}"
                if v.get("consequence"):
                    line += f"\n    → Consequence: {v['consequence']}"
                if v.get("tips_to_avoid"):
                    line += f"\n    → Tip: {v['tips_to_avoid']}"
                if v.get("common_misconception"):
                    line += f"\n    → Misconception: {v['common_misconception']}"

                # Fine (cascade)
                fine = self.get_fine(code, state_code, city_code,
                                     vehicle_codes[0] if vehicle_codes else None)
                if fine:
                    first  = f"₹{fine['first_offence']}"  if fine.get("first_offence")  else "–"
                    repeat = f"₹{fine['repeat_offence']}" if fine.get("repeat_offence") else "–"
                    imp    = f" + jail: {fine['imprisonment']}" if fine.get("imprisonment") else ""
                    src    = fine.get("fine_source","central")
                    line  += f"\n    Fine ({src}): 1st {first} / repeat {repeat}{imp}"

                parts.append(line)

        return "\n".join(parts)

    def describe_corridor(self, code: str) -> Optional[str]:
        nid  = f"corridor:{code}"
        node = self.nodes.get(nid)
        if not node: return None
        rc = self.get_road_class(node["road_class"])
        rc_name = rc["name"] if rc else node["road_class"]
        spd = rc.get("default_speed","?") if rc else "?"
        return f"{node['name']} ({rc_name}, ~{spd} km/h limit)"

    # ── Cached subgraph text + quick fine card ────────────────────────────────

    @lru_cache(maxsize=256)
    def subgraph_text(
        self,
        bucket: str,
        state_code: Optional[str],
        city_code: Optional[str],
        vehicle_fine_class: Optional[str],
        limit: int = 20,
    ) -> str:
        """Cached, hashable wrapper around `subgraph_for_llm` keyed on the
        (bucket, state, city, vehicle_class, limit) tuple — repeat turns reuse it
        instead of rebuilding the same prompt text on every call."""
        veh_codes = [vehicle_fine_class] if vehicle_fine_class else None
        return self.subgraph_for_llm(
            road_bucket   = bucket,
            state_code    = state_code,
            city_code     = city_code,
            vehicle_codes = veh_codes,
            limit         = limit,
        )

    def quick_fine(
        self,
        violation_code: str,
        state_code:     Optional[str] = None,
        city_code:      Optional[str] = None,
        vehicle_fine_class: Optional[str] = None,
    ) -> Optional[dict]:
        """Build the `fine_card` dict directly (no LLM round-trip).

        Mirrors the structure produced by the old `_get_fine_card` so the UI
        contract is unchanged.  Patches from patch_engine are layered on top
        of the base graph result — the base graph is NEVER modified.
        """
        fine = self.get_fine(
            violation_code = violation_code,
            state_code     = state_code,
            city_code      = city_code,
            vehicle_class  = vehicle_fine_class,
        )
        if not fine:
            return None

        vio = self.get_violation(violation_code)
        card = {
            "violation_code":       violation_code,
            "violation_name":       vio["name"]                  if vio else violation_code,
            "mv_section":           vio.get("mv_section")        if vio else None,
            "compoundable":         vio.get("compoundable")      if vio else False,
            "what_to_do_next":      vio.get("what_to_do_next")   if vio else None,
            "tips_to_avoid":        vio.get("tips_to_avoid")     if vio else None,
            "irc_sign_ref":         vio.get("irc_sign_ref")      if vio else None,
            "licence_consequence":  (vio.get("dl_consequence")
                                     or vio.get("consequence"))  if vio else None,
            "fine_first":           fine.get("first_offence"),
            "fine_repeat":          fine.get("repeat_offence"),
            # Set when the repeat amount came from a broader schedule
            # (e.g. city lists only the first offence → central MV Act repeat).
            "fine_repeat_source":   fine.get("repeat_offence_source"),
            "imprisonment":         fine.get("imprisonment"),
            "fine_source":          fine.get("fine_source", "central"),
            "state_code":           fine.get("state_code"),
            "city_code":            fine.get("city_code"),
            "violation_group":      vio.get("grp")               if vio else None,
            # ── Provenance (docs/DATASET_VALIDATION_REPORT.md, scripts/apply_v5_provenance.py)
            # verified   → amount matched the statute; `citation` links the source
            # corrected  → the statute contradicted the old amount; this is the statutory figure
            # unverified → no source could be found; shown, but labelled
            "verify_status":        fine.get("verify_status"),
            "verify_note":          fine.get("verify_note"),
            "citation":             fine.get("citation"),
            "section_status":       vio.get("section_status")    if vio else None,
            # Patch fields — populated below if updates exist, None otherwise
            "patch_fine_first":     None,
            "patch_fine_repeat":    None,
            "patch_effective_date": None,
            "patch_timeline":       None,   # list of {date, fine_first, source}
        }

        # ── Overlay patches (separate table, base graph untouched) ────────────
        try:
            from patch_engine import get_patches
            patches = get_patches(violation_code, state_code, confidence_min=0.75)
            if patches:
                latest = patches[0]   # most recent patch first
                card["patch_fine_first"]     = latest.get("new_fine_first")
                card["patch_fine_repeat"]    = latest.get("new_fine_repeat")
                card["patch_effective_date"] = latest.get("effective_date")

                # Build a human-readable timeline list for the UI
                timeline = []
                base_date = "Before updates"
                if fine.get("first_offence"):
                    timeline.append({
                        "label":      base_date,
                        "fine_first": fine["first_offence"],
                        "fine_repeat": fine.get("repeat_offence"),
                        "source":     "Base dataset",
                    })
                for p in reversed(patches):   # chronological order
                    timeline.append({
                        "label":      f"From {p['effective_date'] or 'recent update'}",
                        "fine_first": p.get("new_fine_first"),
                        "fine_repeat": p.get("new_fine_repeat"),
                        "source":     p.get("source_domain", "gov.in"),
                        "summary":    p.get("rule_summary", ""),
                    })
                card["patch_timeline"] = timeline
        except Exception:
            pass   # Patch engine unavailable — silently fall back to base data

        # Advice text in the graph quotes central-schedule amounts; next to a
        # city/state fine that reads as a contradiction ("Pay ₹5,000" under a
        # ₹1,000 card). Drop any clause quoting an amount the card doesn't carry.
        allowed = card_amounts(card)
        for key in ("what_to_do_next", "tips_to_avoid", "licence_consequence"):
            if card.get(key):
                card[key] = ground_amounts(card[key], allowed)
        return card

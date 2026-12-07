"""Step 2 of triage: which feeder is this complaint about? PURE CODE - the LLM is never asked.

Order of evidence (strongest first):
  1. consumer_ref (or a meter number written in the text) -> meters.feeder_id        confidence 1.0
  2. area_text that exactly matches a feeder area / meter locality                   confidence 0.9
  3. exactly one known area name written inside the complaint text                   confidence 0.8
If the evidence disagrees, points to several feeders, or finds nothing -> feeder_id = None, and the run is
escalated to a human. We NEVER guess.
"""
import re
from dataclasses import dataclass, field

from app.repositories.reference_data import ReferenceData

METER_IN_TEXT = re.compile(r"\bM\d{6}\b", re.IGNORECASE)
CONF_CONSUMER, CONF_AREA, CONF_TEXT = 1.0, 0.9, 0.8


@dataclass
class Resolution:
    feeder_id: str | None            # None = not resolved -> escalate
    confidence: float                # 0.0 when not resolved
    method: str                      # consumer_ref / meter_in_text / area_text / text_mention / conflict / ambiguous / unmatched
    reason: str
    candidates: list[str] = field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return self.feeder_id is not None


def _text(v) -> str:
    """None / NaN / pandas NA -> ''. Anything else -> str. (API input and CSV rows both pass through here.)"""
    return v if isinstance(v, str) else ""


def _norm(s: str | None) -> str:
    """'  Temple   Road. ' -> 'temple road'"""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


class FeederResolver:
    def __init__(self, ref: ReferenceData):
        self.meter_feeder = dict(zip(ref.meters["meter_id"], ref.meters["feeder_id"]))
        # place name -> set of feeders (a set, so an ambiguous name is detected instead of overwritten)
        self.place_feeders: dict[str, set[str]] = {}
        for _, row in ref.feeders.iterrows():
            for area in row["areas_list"]:
                self.place_feeders.setdefault(_norm(area), set()).add(row["feeder_id"])
        for loc, feeder in zip(ref.meters["locality"], ref.meters["feeder_id"]):
            if isinstance(loc, str) and loc.strip():
                self.place_feeders.setdefault(_norm(loc), set()).add(feeder)
        # longest names first, so "industrial estate phase 1" is tried before shorter names
        self.place_names = sorted(self.place_feeders, key=len, reverse=True)

    def _from_meter(self, consumer_ref: str | None, text: str) -> tuple[str | None, str | None, str]:
        ref = (consumer_ref or "").strip().upper()
        if ref and ref in self.meter_feeder:
            return self.meter_feeder[ref], ref, "consumer_ref"
        for m in METER_IN_TEXT.findall(text or ""):
            if m.upper() in self.meter_feeder:
                return self.meter_feeder[m.upper()], m.upper(), "meter_in_text"
        return None, None, ""

    def _from_area(self, area_text: str | None) -> set[str]:
        return set(self.place_feeders.get(_norm(area_text), set()))

    def _from_text(self, text: str) -> tuple[set[str], list[str]]:
        padded = f" {_norm(text)} "
        found = [name for name in self.place_names if f" {name} " in padded]
        feeders = set().union(*(self.place_feeders[n] for n in found)) if found else set()
        return feeders, found

    def strip_place_names(self, text: str) -> str:
        """Remove known place names from a text: 'no power at Hospital Road' -> 'no power at  '."""
        out = f" {_norm(_text(text))} "
        for name in self.place_names:
            out = out.replace(f" {name} ", "  ")
        return out.strip()

    def resolve(self, consumer_ref: str | None, area_text: str | None, text: str) -> Resolution:
        consumer_ref, area_text, text = _text(consumer_ref), _text(area_text), _text(text)
        meter_feeder, meter_id, meter_method = self._from_meter(consumer_ref, text)
        area_feeders = self._from_area(area_text)
        text_feeders, names = self._from_text(text)
        place_feeders = area_feeders or text_feeders

        if meter_feeder:
            if place_feeders and meter_feeder not in place_feeders:     # meter says one feeder, place says another
                return Resolution(None, 0.0, "conflict",
                                  f"meter {meter_id} is on {meter_feeder} but the place points to {sorted(place_feeders)}",
                                  sorted({meter_feeder, *place_feeders}))
            return Resolution(meter_feeder, CONF_CONSUMER, meter_method, f"meter {meter_id} is on {meter_feeder}",
                              [meter_feeder])
        unknown = f"consumer_ref {consumer_ref!r} not found; " if consumer_ref.strip() else ""

        if area_feeders:
            if len(area_feeders) == 1:
                fid = next(iter(area_feeders))
                return Resolution(fid, CONF_AREA, "area_text", f"{unknown}area {area_text!r} is on {fid}", [fid])
            return Resolution(None, 0.0, "ambiguous", f"{unknown}area {area_text!r} matches several feeders",
                              sorted(area_feeders))
        if text_feeders:
            if len(text_feeders) == 1:
                fid = next(iter(text_feeders))
                return Resolution(fid, CONF_TEXT, "text_mention", f"{unknown}text mentions {names} on {fid}", [fid])
            return Resolution(None, 0.0, "ambiguous", f"{unknown}text mentions places on several feeders: {names}",
                              sorted(text_feeders))
        where = f"area {area_text!r} unknown; " if area_text.strip() else ""
        return Resolution(None, 0.0, "unmatched", f"{unknown}{where}no known meter or place found", [])

import pandas as pd
from app.repositories.scores_repo import ScoresRepository
from app.repositories.readings_repo import ReadingsRepository
from app.repositories.labels_repo import LabelsRepository

class AnomalyService:
    def __init__(self, scores, features): self.scores, self.features = scores, features
    def listing(self, feeder_id, top_k, since):
        df = self.scores.copy()
        version = str(df.model_version.iloc[0])
        if since and pd.Timestamp(df.scored_at.max()).date() < since: return {"items": [], "model_version": version}
        if feeder_id: df = df[df.feeder_id == feeder_id]
        items = df.sort_values("rank").head(top_k).to_dict("records")
        resolved = LabelsRepository().resolved_meter_ids()
        for item in items:
            if isinstance(item.get("reasons"), str): item["reasons"] = [item["reasons"]]
            if item.get("meter_id") in resolved: item["flagged"] = False
        return {"items": items, "model_version": version}
    def detail(self, meter_id):
        if not ScoresRepository().meter_exists(meter_id): return None
        row = self.scores[self.scores.meter_id == meter_id]
        if row.empty: return None
        score = row.iloc[0]
        fr = self.features[self.features.meter_id == meter_id]
        fmap = {} if fr.empty else fr.iloc[0].drop(labels=["meter_id"]).to_dict()
        fmap = {k:(None if pd.isna(v) else v.isoformat() if hasattr(v,"isoformat") else v.item() if hasattr(v,"item") else v) for k,v in fmap.items()}
        as_of = pd.Timestamp(self.features.as_of.iloc[0])
        if as_of.tzinfo is None: as_of = as_of.tz_localize("UTC")
        meter, dates, history, peers, low, high = ReadingsRepository().history_and_peers(meter_id, as_of)
        raw_reasons = score.reasons
        if isinstance(raw_reasons, str):
            reasons = [raw_reasons]
        elif raw_reasons is not None and hasattr(raw_reasons, "__iter__"):
            reasons = [str(r) for r in raw_reasons]
        else:
            reasons = []
        feedback_history = LabelsRepository().list_feedback(meter_id)
        return {"meter_id":meter_id,"feeder_id":meter.feeder_id,"category":meter.category,"history_kwh":history,
            "peer_band_kwh":peers,"features":fmap,"history_ts":dates,"peer_band_low_kwh":low,
            "peer_band_high_kwh":high,"score":float(score.score),"rank":int(score["rank"]),"reasons":reasons,"model_version":score.model_version,
            "feedback_history":feedback_history}
    def feedback(self, meter_id, body, request_id, key, actor):
        if not ScoresRepository().meter_exists(meter_id): return None
        return LabelsRepository().save_feedback(meter_id, body, request_id, key, actor)

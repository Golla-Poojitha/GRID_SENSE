import hashlib, json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
from contextlib import contextmanager
from app.core import config
from app.repositories.clean_store import load_clean

@contextmanager
def _file_lock(path):
    """Cross-process lock for the read-check-write idempotency transaction."""
    handle = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0); handle.write(b"0"); handle.flush(); handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if os.name == "nt":
            import msvcrt
            handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()

def load_all_labels():
    base = load_clean("inspection_labels")
    try: feedback = load_clean("feedback_labels")
    except FileNotFoundError: return base
    return pd.concat([base, feedback[base.columns]], ignore_index=True)

class LabelsRepository:
    def save_feedback(self, meter_id, payload, request_id, idempotency_key=None, actor="operator"):
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        seed = idempotency_key or f"{meter_id}|{payload.inspector}|{payload.outcome}|{today}"
        inspection_id = "FB-" + hashlib.sha256(seed.encode()).hexdigest()[:16]
        config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
        path = config.CLEAN_DIR / "feedback_labels.parquet"
        with _file_lock(str(path) + ".lock"):
            rows = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["inspection_id","meter_id","inspected_on","outcome","inspector","created_at"])
            if inspection_id in set(rows.inspection_id): return inspection_id, "already_recorded"
            now = pd.Timestamp.now(tz="UTC")
            rows = pd.concat([rows, pd.DataFrame([{"inspection_id":inspection_id,"meter_id":meter_id,"inspected_on":pd.Timestamp(today).date(),"outcome":payload.outcome,"inspector":payload.inspector,"created_at":now}])], ignore_index=True)
            rows.to_parquet(path, index=False)
            audit_path = config.CLEAN_DIR / "audit_log.parquet"
            audit = pd.read_parquet(audit_path) if audit_path.exists() else pd.DataFrame(columns=["actor","action","object","ts","request_id","detail"])
            detail = json.dumps({"inspection_id":inspection_id,"outcome":payload.outcome,"inspector":payload.inspector,"notes":payload.notes})
            audit = pd.concat([audit, pd.DataFrame([{"actor":actor,"action":"inspection_feedback","object":meter_id,"ts":now,"request_id":request_id,"detail":detail}])], ignore_index=True)
            audit.to_parquet(audit_path, index=False)
        return inspection_id, "created"

    def resolved_meter_ids(self) -> set[str]:
        path = config.CLEAN_DIR / "feedback_labels.parquet"
        if not path.exists():
            return set()
        rows = pd.read_parquet(path)
        if rows.empty or "meter_id" not in rows.columns or "outcome" not in rows.columns:
            return set()
        resolved = rows[rows["outcome"].isin(["confirmed", "false_positive", "no_issue"])]
        return {str(meter_id) for meter_id in resolved["meter_id"].dropna()}

    def list_feedback(self, meter_id: str) -> list[dict]:
        path = config.CLEAN_DIR / "feedback_labels.parquet"
        if not path.exists():
            return []
        rows = pd.read_parquet(path)
        if rows.empty:
            return []
        matched = rows[rows["meter_id"] == meter_id].copy()
        if matched.empty:
            return []
        notes_by_id: dict[str, str | None] = {}
        audit_path = config.CLEAN_DIR / "audit_log.parquet"
        if audit_path.exists():
            audit = pd.read_parquet(audit_path)
            if not audit.empty and "detail" in audit.columns:
                audit_rows = audit[(audit["action"] == "inspection_feedback") & (audit["object"] == meter_id)]
                for raw_detail in audit_rows["detail"].dropna():
                    try:
                        parsed = json.loads(str(raw_detail))
                    except (TypeError, ValueError):
                        continue
                    if isinstance(parsed, dict) and parsed.get("inspection_id"):
                        notes_by_id[str(parsed["inspection_id"])] = parsed.get("notes")
        if "created_at" in matched.columns:
            matched = matched.sort_values("created_at", ascending=False)
        records = []
        for _, row in matched.iterrows():
            inspection_id = str(row["inspection_id"])
            inspected_on = row.get("inspected_on")
            created_at = row.get("created_at")
            records.append({
                "inspection_id": inspection_id,
                "outcome": str(row["outcome"]),
                "inspector": str(row["inspector"]),
                "inspected_on": inspected_on.isoformat() if hasattr(inspected_on, "isoformat") else str(inspected_on),
                "notes": notes_by_id.get(inspection_id),
                "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else (None if pd.isna(created_at) else str(created_at)),
            })
        return records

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

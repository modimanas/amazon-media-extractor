import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Workspace


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def current_workspace(
    x_workspace_id: str | None = Header(default=None),
    x_workspace_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Workspace:
    if not x_workspace_id or not x_workspace_key:
        raise HTTPException(401, "Missing workspace credentials")
    ws = db.get(Workspace, x_workspace_id)
    if not ws or not hmac.compare_digest(ws.secret_hash, hash_key(x_workspace_key)):
        raise HTTPException(401, "Unknown workspace")
    now = datetime.now(timezone.utc)
    last = ws.last_seen_at if ws.last_seen_at.tzinfo else ws.last_seen_at.replace(tzinfo=timezone.utc)
    if now - last > timedelta(minutes=10):
        ws.last_seen_at = now
        db.commit()
    return ws

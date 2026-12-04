from __future__ import annotations

from ..models import AuditLog


def record(db, workspace_id: str | None, user_id: str | None, action: str, summary: str = "", target_type: str = "", target_id: str = "", ip: str | None = None) -> None:
    db.add(AuditLog(workspace_id=workspace_id, user_id=user_id, action=action, summary=summary[:255], target_type=target_type, target_id=target_id or "", ip=ip))

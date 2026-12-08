"""搜索、通知、实际读取记录、全局审计路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from .. import models as m
from .. import services as svc
from .. import schemas as sc
from ..serializers import notification_out, audit_out, version_out

router = APIRouter()


@router.post("/search")
def search(payload: sc.SearchIn, db: Session = Depends(get_db),
           user: m.User = Depends(get_current_user)):
    return svc.search(db, user, payload.keyword)


@router.get("/notifications")
def list_notifications(db: Session = Depends(get_db),
                       user: m.User = Depends(get_current_user)):
    rows = db.scalars(select(m.Notification).where(
        m.Notification.user_id == user.id
    ).order_by(m.Notification.id.desc()).limit(200)).all()
    return [notification_out(n) for n in rows]


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: int, db: Session = Depends(get_db),
              user: m.User = Depends(get_current_user)):
    n = db.get(m.Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(status_code=404, detail="通知不存在")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@router.post("/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db),
                  user: m.User = Depends(get_current_user)):
    for n in db.scalars(select(m.Notification).where(
        m.Notification.user_id == user.id,
        m.Notification.is_read == False,  # noqa: E712
    )).all():
        n.is_read = True
    db.commit()
    return {"ok": True}


@router.get("/read-events")
def my_read_events(db: Session = Depends(get_db),
                   user: m.User = Depends(get_current_user)):
    """普通成员实际读取记录：读到的分享、版本与逻辑日，供更正影响追查。"""
    rows = db.scalars(select(m.ReadEvent).where(
        m.ReadEvent.user_id == user.id
    ).order_by(m.ReadEvent.id)).all()
    out = []
    for ev in rows:
        share = db.get(m.Share, ev.share_id)
        community = db.get(m.Community, share.community_id)
        post = db.get(m.Post, share.post_id)
        version = db.get(m.PostVersion, ev.version_id) if ev.version_id else None
        out.append({
            "id": ev.id, "day": ev.day,
            "community_name": community.name,
            "share_id": share.id, "post_id": post.id,
            "post_title": version.title if version else None,
            "version_no": version.version_no if version else None,
        })
    return out


@router.get("/posts/{post_id}/read-trace")
def post_read_trace(post_id: int, db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    """作者与版务追查：各社区成员实际读到过该稿哪些版本。"""
    post = db.get(m.Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="共享稿不存在")
    share_ids = [s.id for s in db.scalars(select(m.Share).where(
        m.Share.post_id == post_id)).all()]
    if post.author_id != user.id:
        allowed = svc.accessible_community_ids(db, user.id)
        shares = db.scalars(select(m.Share).where(m.Share.post_id == post_id)).all()
        if not any(s.community_id in allowed and svc.is_moderator(
                db, s.community_id, user.id) for s in shares):
            raise HTTPException(status_code=403, detail="只有作者或相关社区版务可查看读取追查")
        share_ids = [s.id for s in shares if s.community_id in allowed]
    events = db.scalars(select(m.ReadEvent).where(
        m.ReadEvent.share_id.in_(share_ids)
    ).order_by(m.ReadEvent.id)).all()
    out = []
    for ev in events:
        u = db.get(m.User, ev.user_id)
        share = db.get(m.Share, ev.share_id)
        community = db.get(m.Community, share.community_id)
        v = db.get(m.PostVersion, ev.version_id)
        out.append({
            "day": ev.day, "reader": {"id": u.id, "display_name": u.display_name},
            "community_name": community.name, "version_no": v.version_no,
        })
    return out


@router.get("/audit")
def global_audit(limit: int = 300, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    if not user.is_platform_admin:
        raise HTTPException(status_code=403, detail="只有平台管理员可看全局审计")
    rows = db.scalars(select(m.AuditEvent).order_by(
        m.AuditEvent.id.desc()).limit(min(limit, 500))).all()
    return [audit_out(db, e) for e in rows]


@router.get("/health")
def health():
    return {"ok": True, "service": "community-shared-source"}

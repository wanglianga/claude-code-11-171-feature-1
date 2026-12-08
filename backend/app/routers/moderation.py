"""分区回复、引用、撤回、版务移除与举报路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, load_community, load_share
from .. import models as m
from .. import services as svc
from .. import schemas as sc
from ..serializers import reply_out, report_out

router = APIRouter()


@router.get("/shares/{share_id}/replies")
def list_replies(share_id: int, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    share = load_share(share_id, db)
    community = db.get(m.Community, share.community_id)
    try:
        svc.require_view(db, community, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    rows = db.scalars(select(m.Reply).where(
        m.Reply.share_id == share_id
    ).order_by(m.Reply.id)).all()
    return [reply_out(db, r, user) for r in rows]


@router.post("/shares/{share_id}/replies")
def create_reply(share_id: int, payload: sc.ReplyIn,
                 db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    share = load_share(share_id, db)
    try:
        r = svc.create_reply(db, user, share, payload.body,
                             svc.current_day(db), payload.source_reply_id)
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return reply_out(db, r, user)


@router.post("/replies/{reply_id}/withdraw")
def withdraw_reply(reply_id: int, db: Session = Depends(get_db),
                   user: m.User = Depends(get_current_user)):
    r = db.get(m.Reply, reply_id)
    if r is None:
        raise HTTPException(status_code=404, detail="回复不存在")
    try:
        svc.withdraw_reply(db, user, r, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return reply_out(db, r, user)


@router.post("/replies/{reply_id}/moderator-remove")
def moderator_remove(reply_id: int, payload: sc.ReplyRemoveIn,
                     db: Session = Depends(get_db),
                     user: m.User = Depends(get_current_user)):
    r = db.get(m.Reply, reply_id)
    if r is None:
        raise HTTPException(status_code=404, detail="回复不存在")
    try:
        svc.moderator_remove_reply(db, user, r, payload.reason, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return reply_out(db, r, user)


@router.post("/communities/{community_id}/reports")
def create_report(community_id: int, payload: sc.ReportIn,
                  db: Session = Depends(get_db),
                  user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        rp = svc.create_report(db, user, c, payload.target_type, payload.target_id,
                               payload.reason, payload.detail, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return report_out(db, rp, include_identity=True)


@router.get("/communities/{community_id}/reports")
def list_reports(community_id: int, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        svc.require_moderator(db, c, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    rows = db.scalars(select(m.Report).where(
        m.Report.community_id == community_id
    ).order_by(m.Report.id.desc())).all()
    # 举报原因与举报人只给本区必要版务
    return [report_out(db, rp, include_identity=True) for rp in rows]


@router.post("/reports/{report_id}/resolve")
def resolve_report(report_id: int, payload: sc.ReportResolveIn,
                   db: Session = Depends(get_db),
                   user: m.User = Depends(get_current_user)):
    rp = db.get(m.Report, report_id)
    if rp is None:
        raise HTTPException(status_code=404, detail="举报不存在")
    try:
        svc.resolve_report(db, user, rp, payload.outcome, payload.mod_note,
                           svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return report_out(db, rp, include_identity=True)

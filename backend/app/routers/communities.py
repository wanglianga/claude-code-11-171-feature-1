"""认证、逻辑日历、社区与成员管理路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, load_community
from .. import models as m
from .. import services as svc
from .. import schemas as sc
from ..security import verify_password, new_token
from ..serializers import user_out, community_out, audit_out

router = APIRouter()


@router.post("/auth/login", response_model=sc.TokenOut)
def login(payload: sc.LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(m.User).where(m.User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="账号或密码错误（均为虚构测试账号）")
    token = new_token()
    db.add(m.AuthToken(token=token, user_id=user.id, created_day=svc.current_day(db)))
    db.commit()
    return {"token": token, "user": user_out(user)}


@router.post("/auth/logout")
def logout(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    db.query(m.AuthToken).filter(m.AuthToken.user_id == user.id).delete()
    db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(user: m.User = Depends(get_current_user)):
    return user_out(user)


@router.get("/calendar")
def get_calendar(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    return {"current_day": svc.current_day(db)}


@router.post("/calendar/advance")
def advance_calendar(payload: sc.DayAdvanceIn,
                     db: Session = Depends(get_db),
                     user: m.User = Depends(get_current_user)):
    day = svc.advance_day(db, payload.days)
    # 同步事件逻辑时钟的“日”标尺并处理活动到期（再次确认/报到/邀约）
    from .. import events_service as evts
    state = db.get(m.AppState, 1)
    if state is not None and state.clock_minute is None:
        state.clock_minute = 9 * 60
    evts.settle_all(db)
    svc.audit(db, day, "calendar.advance", user.id,
              details={"by": user.username, "days": payload.days})
    db.commit()
    return {"current_day": day}


@router.get("/communities")
def list_communities(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    rows = db.scalars(select(m.Community).order_by(m.Community.id)).all()
    return [community_out(db, c, user.id) for c in rows]


@router.get("/communities/{community_id}")
def get_community(community_id: int, db: Session = Depends(get_db),
                  user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    return community_out(db, c, user.id)


@router.post("/communities/{community_id}/apply")
def apply(community_id: int, payload: sc.ApplyIn,
          db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        ms = svc.apply_membership(db, user, c, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": ms.id, "status": ms.status}


@router.post("/communities/{community_id}/membership-decision")
def membership_decision(community_id: int, payload: sc.MembershipDecisionIn,
                        db: Session = Depends(get_db),
                        user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        ms = svc.decide_membership(db, user, c, payload.user_id, payload.approve,
                                   payload.reason, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": ms.id, "status": ms.status}


@router.post("/communities/{community_id}/moderator")
def set_moderator(community_id: int, payload: sc.ModeratorIn,
                  db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        ms = svc.set_moderator(db, user, c, payload.user_id, payload.make_mod,
                               svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": ms.id, "role": ms.role}


@router.post("/communities/{community_id}/remove-membership")
def remove_membership(community_id: int, payload: sc.RemoveMembershipIn,
                      db: Session = Depends(get_db),
                      user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        ms = svc.remove_membership(db, user, c, payload.user_id, payload.reason,
                                   svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": ms.id, "status": ms.status}


@router.get("/communities/{community_id}/members")
def list_members(community_id: int, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        svc.require_view(db, c, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    rows = db.scalars(select(m.Membership).where(
        m.Membership.community_id == community_id
    ).order_by(m.Membership.id)).all()
    out = []
    for ms in rows:
        u = db.get(m.User, ms.user_id)
        out.append({
            "membership_id": ms.id, "user": user_out(u), "role": ms.role,
            "status": ms.status, "applied_day": ms.applied_day,
            "decided_day": ms.decided_day, "decision_reason": ms.decision_reason,
            "is_owner": c.owner_id == u.id,
        })
    return out


@router.get("/communities/{community_id}/audit")
def community_audit(community_id: int, db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        svc.require_moderator(db, c, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    rows = db.scalars(select(m.AuditEvent).where(
        m.AuditEvent.community_id == community_id
    ).order_by(m.AuditEvent.id.desc()).limit(300)).all()
    return [audit_out(db, e) for e in rows]

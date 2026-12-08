"""活动发布、个人报名、候补邀约、接待签到与主办变更路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from .. import models as m
from .. import services as svc
from .. import events_service as evts
from .. import event_schemas as sc
from .. import event_serializers as es

router = APIRouter()


def _domain_error(e: Exception) -> HTTPException:
    if isinstance(e, svc.DomainError):
        return HTTPException(status_code=e.status, detail=e.message)
    return HTTPException(status_code=400, detail=str(e))


# ---------- 可推进逻辑时钟（精确到分钟） ----------

@router.get("/clock")
def get_clock(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    return evts.clock_out(db)


@router.post("/clock/set")
def set_clock(payload: sc.ClockSetIn, db: Session = Depends(get_db),
              user: m.User = Depends(get_current_user)):
    out = evts.set_clock(db, payload.day, payload.minute)
    svc.audit(db, payload.day, "clock.set", user.id,
              details={"by": user.username, "day": payload.day, "minute": payload.minute})
    db.commit()
    return out


@router.post("/clock/advance-minutes")
def advance_minutes(payload: sc.ClockAdvanceIn, db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    out = evts.advance_minutes(db, payload.minutes)
    svc.audit(db, out["current_day"], "clock.advance_minutes", user.id,
              details={"by": user.username, "minutes": payload.minutes, "now_min": out["now_min"]})
    db.commit()
    return out


# ---------- 活动列表与发布 ----------

@router.get("/events")
def list_events(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    evts.settle_all(db)
    db.commit()
    return [es.event_list_out(db, ev, user) for ev in evts.list_events(db)]


@router.post("/events")
def create_event(payload: sc.EventCreateIn, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    try:
        data = payload.model_dump()
        ev = evts.create_event(db, user, data)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.event_detail_out(db, ev, user)


@router.get("/events/{event_id}")
def get_event(event_id: int, db: Session = Depends(get_db),
              user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    evts.settle_event(db, ev)
    db.commit()
    return es.event_detail_out(db, ev, user)


@router.post("/events/{event_id}/settle")
def settle_event(event_id: int, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    actions = evts.settle_event(db, ev)
    db.commit()
    return {"ok": True, "actions": actions, "event": es.event_detail_out(db, ev, user)}


# ---------- 个人报名 ----------

@router.post("/events/{event_id}/register")
def register(event_id: int, payload: sc.RegisterIn, db: Session = Depends(get_db),
             user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        reg = evts.register_for_event(db, user, ev, phone=payload.contact_phone)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.registration_out(db, reg, user, now_minute=evts.now_min(db))


@router.post("/event-registrations/{reg_id}/cancel")
def cancel_registration(reg_id: int, payload: sc.CancelRegistrationIn,
                        db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    reg = db.get(m.EventRegistration, reg_id)
    if reg is None:
        raise HTTPException(status_code=404, detail="报名记录不存在")
    try:
        reg = evts.cancel_registration(db, user, reg, reason=payload.reason)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    ev = db.get(m.Event, reg.event_id)
    return es.registration_out(db, reg, user, now_minute=evts.now_min(db))


@router.post("/event-registrations/{reg_id}/reconfirm")
def reconfirm_registration(reg_id: int, payload: sc.ReconfirmIn,
                           db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    reg = db.get(m.EventRegistration, reg_id)
    if reg is None:
        raise HTTPException(status_code=404, detail="报名记录不存在")
    try:
        reg = evts.reconfirm_registration(db, user, reg, note=payload.note)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.registration_out(db, reg, user, now_minute=evts.now_min(db))


# ---------- 候补邀约 ----------

@router.post("/event-invites/{invite_id}/accept")
def accept_invite(invite_id: int, db: Session = Depends(get_db),
                  user: m.User = Depends(get_current_user)):
    try:
        inv, reg = evts.accept_invite(db, user, invite_id)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return {"ok": True, "invite": es.invite_out(inv, evts.now_min(db)),
            "registration": es.registration_out(db, reg, user, now_minute=evts.now_min(db))}


@router.post("/event-invites/{invite_id}/decline")
def decline_invite(invite_id: int, db: Session = Depends(get_db),
                   user: m.User = Depends(get_current_user)):
    try:
        inv = evts.decline_invite(db, user, invite_id)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return {"ok": True, "invite": es.invite_out(inv, evts.now_min(db))}


# ---------- 接待签到 ----------

@router.get("/events/{event_id}/roster")
def roster(event_id: int, db: Session = Depends(get_db),
           user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    evts.settle_event(db, ev)
    if not evts.can_checkin(db, ev, user):
        raise HTTPException(status_code=403, detail="只有活动主办或在岗接待岗可查看接待名册")
    db.commit()
    return es.roster_out(db, ev, user)


@router.post("/events/{event_id}/checkin")
def checkin(event_id: int, payload: sc.CheckInIn, db: Session = Depends(get_db),
            user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        ci = evts.check_in(db, user, ev, code=payload.code,
                           registration_id=payload.registration_id)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    reg = db.get(m.EventRegistration, ci.registration_id)
    return {"ok": True, "checkin": es.registration_out(
        db, reg, user, include_contact=True, now_minute=evts.now_min(db))["checkin"],
        "registration": es.registration_out(db, reg, user, include_contact=True,
                                            now_minute=evts.now_min(db))}


@router.post("/events/{event_id}/walkin")
def walkin(event_id: int, payload: sc.WalkInIn, db: Session = Depends(get_db),
           user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        ci = evts.walkin_admit(db, user, ev, payload.username, phone=payload.contact_phone)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    reg = db.get(m.EventRegistration, ci.registration_id)
    return {"ok": True,
            "checkin": es.registration_out(db, reg, user, include_contact=True,
                                          now_minute=evts.now_min(db))["checkin"]}


# ---------- 主办管理：接待岗 / 资格例外 / 变更 / 取消 / 审计 ----------

@router.get("/events/{event_id}/staff")
def list_staff(event_id: int, db: Session = Depends(get_db),
               user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    evts.require_manage(db, ev, user)
    return es.staff_list_out(db, ev)


@router.post("/events/{event_id}/staff")
def grant_staff(event_id: int, payload: sc.StaffIn, db: Session = Depends(get_db),
                user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        row = evts.grant_staff(db, user, ev, payload.username, payload.reason)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.staff_list_out(db, ev)


@router.post("/events/{event_id}/staff/revoke")
def revoke_staff(event_id: int, payload: sc.StaffRevokeIn,
                 db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        evts.revoke_staff(db, user, ev, payload.username, payload.reason)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.staff_list_out(db, ev)


@router.get("/events/{event_id}/exceptions")
def list_exceptions(event_id: int, db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    evts.require_manage(db, ev, user)
    return es.exception_list_out(db, ev)


@router.post("/events/{event_id}/exceptions")
def add_exception(event_id: int, payload: sc.ExceptionIn,
                  db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        evts.add_exception(db, user, ev, payload.username, payload.reason)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.exception_list_out(db, ev)


@router.post("/events/{event_id}/change")
def change_event(event_id: int, payload: sc.EventChangeIn,
                 db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        ev = evts.change_event(db, user, ev, payload.model_dump(exclude_unset=True))
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.event_detail_out(db, ev, user)


@router.post("/events/{event_id}/cancel")
def cancel_event(event_id: int, payload: sc.EventCancelIn,
                 db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    try:
        ev = evts.cancel_event(db, user, ev, payload.reason)
        db.commit()
    except svc.DomainError as e:
        db.rollback()
        raise _domain_error(e)
    return es.event_detail_out(db, ev, user)


@router.get("/events/{event_id}/audit")
def event_audit(event_id: int, db: Session = Depends(get_db),
                user: m.User = Depends(get_current_user)):
    ev = evts.get_event(db, event_id)
    evts.require_manage(db, ev, user)
    return es.audit_list_out(db, ev)

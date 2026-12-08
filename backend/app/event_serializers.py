"""活动模块序列化：权限相关字段在此收敛——联系方式/名册只对主办与在岗接待开放。"""
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from . import models as m
from . import events_service as evts
from .serializers import user_out, audit_out


MODE_TEXT = {
    m.COMMIT_FIRM: "报名即确定契约：合格报名立即占确定名额，无需再次回应；"
                  "未主动退出者保留到常规报到时限，超时未签到才释放并递补候补。",
    m.COMMIT_RECONFIRM: "再次确认契约：报名先获候选范围，须在约定时点前本人再次确认才转确定；"
                       "截止未回应即释放候选，候补可提前获得补位机会，但多一次确认回应。",
}


def _time_fields(abs_min: int | None) -> dict:
    if abs_min is None:
        return {"at_min": None, "day": None, "minute": None, "time": None, "label": None}
    day, minute = evts.abs_to_day_minute(abs_min)
    return {
        "at_min": abs_min, "day": day, "minute": minute,
        "time": evts.hm(minute), "label": evts.label(abs_min),
    }


def invite_out(inv: m.WaitlistInvite, now_minute: int) -> dict:
    reg = None
    return {
        "id": inv.id, "registration_id": inv.registration_id,
        "status": inv.status, "status_text": evts.INV_STATUS_TEXT.get(inv.status, inv.status),
        "offered": _time_fields(inv.offered_min),
        "expires": _time_fields(inv.expires_min),
        "responded": _time_fields(inv.responded_min) if inv.responded_min is not None else None,
        "remaining_minutes": max(0, inv.expires_min - now_minute) if inv.status == m.INV_OFFERED else 0,
        "is_expired_now": inv.status == m.INV_OFFERED and now_minute >= inv.expires_min,
        "token": inv.token,
    }


def registration_out(db: Session, reg: m.EventRegistration, viewer: m.User,
                     *, include_contact: bool = False, include_code: bool = False,
                     now_minute: int | None = None) -> dict:
    now_minute = now_minute if now_minute is not None else evts.now_min(db)
    owner = reg.user_id == viewer.id
    data = {
        "id": reg.id, "event_id": reg.event_id, "user_id": reg.user_id,
        "user": user_out(db.get(m.User, reg.user_id)),
        "apply_order": reg.apply_order,
        "source": reg.source,
        "status": reg.status,
        "status_text": evts.STATUS_TEXT.get(reg.status, reg.status),
        "queue_position": evts.queue_position(db, reg) if reg.status == m.REG_WAITLIST else None,
        "applied": _time_fields(reg.applied_min),
        "candidate_at": _time_fields(reg.candidate_at_min),
        "confirmed_at": _time_fields(reg.confirmed_at_min),
        "checked_in_at": _time_fields(reg.checked_in_at_min),
        "lapsed_at": _time_fields(reg.lapsed_at_min),
        "cancelled_at": _time_fields(reg.cancelled_at_min),
        "cancel_source": reg.cancel_source,
        "cancel_reason": reg.cancel_reason,
        "reconfirm_note": reg.reconfirm_note,
        "code_version": reg.code_version,
        "has_checkin": reg.checkin is not None,
    }
    # 姓名/联系方式：本人看自己的；接待岗/主办看名册时按 include_contact 开放
    if include_contact or owner:
        data["contact_name"] = reg.contact_name
        data["contact_phone"] = reg.contact_phone
    else:
        data["contact_name"] = None
        data["contact_phone"] = None
    if include_code or owner:
        data["checkin_qr_payload"] = evts.personal_qr_payload(
            db.get(m.Event, reg.event_id), reg) if (owner or include_code) else None
        data["checkin_code"] = reg.checkin_code if (owner and reg.status == m.REG_CONFIRMED
                                                     and reg.checkin is None) else None
    inv = evts.latest_invite(db, reg)
    data["invite"] = invite_out(inv, now_minute) if inv is not None else None
    if reg.checkin is not None:
        ci = reg.checkin
        staff = db.get(m.User, ci.staff_id)
        data["checkin"] = {
            "id": ci.id, "minute": ci.minute, "day": ci.day,
            "at": _time_fields(ci.minute), "source": ci.source,
            "staff": user_out(staff) if staff else None,
            "actual_user": user_out(db.get(m.User, ci.user_id)),
        }
    else:
        data["checkin"] = None
    return data


def counts_out(db: Session, ev: m.Event) -> dict:
    def c(statuses, source=None):
        q = select(func.count(m.EventRegistration.id)).where(
            m.EventRegistration.event_id == ev.id,
            m.EventRegistration.status.in_(statuses))
        if source:
            q = q.where(m.EventRegistration.source == source)
        return db.scalar(q) or 0

    return {
        "seats": ev.seats,
        "held": evts.held_count(db, ev),
        "confirmed": c([m.REG_CONFIRMED]),
        "candidate": c([m.REG_CANDIDATE]),
        "change_pending": c([m.REG_CHANGE_PENDING]),
        "waitlist": c([m.REG_WAITLIST]),
        "checked_in": db.scalar(select(func.count(m.EventCheckIn.id)).where(
            m.EventCheckIn.event_id == ev.id)) or 0,
        "cancelled": c([m.REG_CANCELLED]),
        "lapsed": c([m.REG_LAPSED]),
        "passed": c([m.REG_PASSED]),
        "no_show": c([m.REG_NO_SHOW]),
        "remaining": max(0, ev.seats - evts.held_count(db, ev)),
    }


def event_base(db: Session, ev: m.Event, viewer: m.User) -> dict:
    host = db.get(m.User, ev.host_id)
    community = db.get(m.Community, ev.eligibility_community_id) if ev.eligibility_community_id else None
    now_minute = evts.now_min(db)
    return {
        "id": ev.id,
        "title": ev.title,
        "host": user_out(host) if host else None,
        "approval_note": ev.approval_note,
        "location": ev.location,
        "eligibility_type": ev.eligibility_type,
        "eligibility_tag": ev.eligibility_tag,
        "eligibility_community_id": ev.eligibility_community_id,
        "eligibility_community_name": community.name if community else None,
        "eligibility_text": ev.eligibility_text,
        "commitment_mode": ev.commitment_mode,
        "commitment_text": MODE_TEXT.get(ev.commitment_mode, ev.commitment_mode),
        "seats": ev.seats,
        "start": _time_fields(ev.start_min),
        "checkin_open": _time_fields(ev.checkin_open_min),
        "checkin_deadline": _time_fields(ev.checkin_deadline_min),
        "walkin_deadline": _time_fields(ev.walkin_deadline_min),
        "reconfirm_deadline": _time_fields(ev.reconfirm_deadline_min),
        "signup_deadline": _time_fields(ev.signup_deadline_min),
        "invite_ttl_minutes": ev.invite_ttl_minutes,
        "rules_text": ev.rules_text,
        "status": ev.status,
        "schedule_version": ev.schedule_version,
        "created": _time_fields(ev.created_min),
        "cancelled": _time_fields(ev.cancelled_at_min) if ev.cancelled_at_min else None,
        "cancel_reason": ev.cancel_reason,
        "counts": counts_out(db, ev),
        "now": evts.clock_out(db),
        "my_staff_role": (
            "host" if ev.host_id == viewer.id or viewer.is_platform_admin
            else ("reception" if evts.active_staff(db, ev, viewer.id) else None)
        ),
        "can_manage": evts.can_manage(db, ev, viewer),
        "can_checkin": evts.can_checkin(db, ev, viewer),
    }


def event_list_out(db: Session, ev: m.Event, viewer: m.User) -> dict:
    data = event_base(db, ev, viewer)
    mine = db.scalar(select(m.EventRegistration).where(
        m.EventRegistration.event_id == ev.id,
        m.EventRegistration.user_id == viewer.id))
    data["my_registration"] = registration_out(
        db, mine, viewer, now_minute=evts.now_min(db)) if mine else None
    # 列表不携带接待台二维码与名册
    data.pop("desk_qr_payload", None)
    return data


def event_detail_out(db: Session, ev: m.Event, viewer: m.User) -> dict:
    data = event_base(db, ev, viewer)
    mine = db.scalar(select(m.EventRegistration).where(
        m.EventRegistration.event_id == ev.id,
        m.EventRegistration.user_id == viewer.id))
    data["my_registration"] = registration_out(
        db, mine, viewer, now_minute=evts.now_min(db)) if mine else None
    if data["can_checkin"]:
        data["desk_qr_payload"] = evts.desk_qr_payload(ev)
        data["desk_qr_token"] = ev.qr_token
    # 主办/接待可见的在岗接待与例外数量提示（明细走专门管理接口）
    data["staff_count"] = db.scalar(select(func.count(m.EventStaff.id)).where(
        m.EventStaff.event_id == ev.id, m.EventStaff.status == m.STAFF_ACTIVE)) or 0
    data["exception_count"] = db.scalar(select(func.count(m.EventQualificationException.id)).where(
        m.EventQualificationException.event_id == ev.id)) or 0
    return data


def roster_out(db: Session, ev: m.Event, viewer: m.User) -> dict:
    """接待名册：含姓名/联系方式/签到事实；调用方必须已通过 can_checkin。"""
    rows = db.scalars(select(m.EventRegistration).where(
        m.EventRegistration.event_id == ev.id).order_by(
        m.EventRegistration.apply_order, m.EventRegistration.id)).all()
    now_minute = evts.now_min(db)
    return {
        "event": event_base(db, ev, viewer),
        "registrations": [
            registration_out(db, r, viewer, include_contact=True,
                              include_code=True, now_minute=now_minute) for r in rows
        ],
    }


def staff_list_out(db: Session, ev: m.Event) -> list[dict]:
    rows = db.scalars(select(m.EventStaff).where(
        m.EventStaff.event_id == ev.id).order_by(m.EventStaff.id)).all()
    out = []
    for row in rows:
        u = db.get(m.User, row.user_id)
        granter = db.get(m.User, row.granted_by_id) if row.granted_by_id else None
        revoker = db.get(m.User, row.revoked_by_id) if row.revoked_by_id else None
        out.append({
            "id": row.id, "user": user_out(u) if u else None,
            "role": row.role, "status": row.status,
            "reason": row.reason,
            "granted": _time_fields(row.granted_min) if row.granted_min else None,
            "revoked": _time_fields(row.revoked_min) if row.revoked_min else None,
            "granted_by": user_out(granter) if granter else None,
            "revoked_by": user_out(revoker) if revoker else None,
        })
    return out


def exception_list_out(db: Session, ev: m.Event) -> list[dict]:
    rows = db.scalars(select(m.EventQualificationException).where(
        m.EventQualificationException.event_id == ev.id).order_by(
        m.EventQualificationException.id.desc())).all()
    out = []
    for row in rows:
        u = db.get(m.User, row.user_id)
        granter = db.get(m.User, row.granted_by_id)
        out.append({
            "id": row.id, "user": user_out(u) if u else None,
            "reason": row.reason, "granted": _time_fields(row.granted_min),
            "granted_by": user_out(granter) if granter else None,
        })
    return out


def audit_list_out(db: Session, ev: m.Event) -> list[dict]:
    return [audit_out(db, e) for e in evts.event_audit(db, ev)]

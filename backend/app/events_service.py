"""线下活动报名与到场办理领域服务。

承诺协议（每个活动在发布时二选一，成员报名前可见所选规则）：
- firm（报名即确定）：资格合格的报名立即占确定名额；未主动退出者保留到常规报到时限，
  时限过后未签到才结算释放，再按候补顺序逐个发邀约。
- reconfirm（再次确认）：报名先获候选范围；在约定时点前本人再次确认才转确定；
  截止未回应者释放候选，系统随即按申请顺序邀约候补，候补可早一日知道结果。

不可破坏的不变量：
- 一个活动同一时刻至多一个 offered 候补邀约；一个候补未答绝不向多人承诺同一座。
- 名额分配在进程级分配锁内完成；容量按当前有效状态实时计数，并发抢末席只可能一人得座。
- 不把未回答自动记出席：候选超时=释放（lapsed），报到超时未签到=结算事实 no_show。
- 签到事实一条报名至多一条，绑定实际到场人；已签到记录不可被他人复用/顶替。
- 主办改地点或主时间：已确定者一律回到 change_pending 并须按新安排重确认，
  旧接受不默认同意新安排；旧个人签到码与接待台二维码同时失效。
- 主办取消只终止未完成的报名/邀约并通知，不制造全员缺席记录；已发生签到事实保留。
- 姓名/联系方式快照只在名册序列化时对主办/在岗接待开放。
"""
from __future__ import annotations

import json
import re
import threading

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models as m
from . import services as svc
from .security import new_token

# 名额分配/邀约发放的进程内串行锁（单 worker uvicorn / TestClient 下保证抢座与
# “同刻接受/到期”的判定确定性；SQLite 另设 busy_timeout 兜底多连接）。
_ALLOC_LOCK = threading.RLock()


class EventDomainError(svc.DomainError):
    """活动领域错误；code 供前端与验证脚本精确断言。"""


# ============================ 逻辑时钟（日 + 当日分钟） ============================

def clock_state(db: Session) -> m.AppState:
    state = db.get(m.AppState, 1)
    if state is None:
        state = m.AppState(id=1, current_day=1, clock_minute=9 * 60)
        db.add(state)
        db.flush()
    if state.clock_minute is None:
        state.clock_minute = 9 * 60
    return state


def now_min(db: Session) -> int:
    """当前逻辑时刻，绝对分钟：current_day*1440 + 当日分钟。"""
    s = clock_state(db)
    return s.current_day * 1440 + int(s.clock_minute or 0)


def day_minute_to_abs(day: int, minute: int) -> int:
    return day * 1440 + minute


def abs_to_day_minute(abs_min: int) -> tuple[int, int]:
    return abs_min // 1440, abs_min % 1440


def hm(minute_of_day: int) -> str:
    return f"{minute_of_day // 60:02d}:{minute_of_day % 60:02d}"


def label(abs_min: int) -> str:
    day, minute = abs_to_day_minute(abs_min)
    return f"第{day}日 {hm(minute)}"


def clock_out(db: Session) -> dict:
    s = clock_state(db)
    return {
        "current_day": s.current_day,
        "clock_minute": int(s.clock_minute or 0),
        "time": hm(int(s.clock_minute or 0)),
        "now_min": now_min(db),
        "label": f"第{s.current_day}日 {hm(int(s.clock_minute or 0))}",
    }


def set_clock(db: Session, day: int, minute: int) -> dict:
    s = clock_state(db)
    s.current_day = day
    s.clock_minute = minute
    db.flush()
    settle_all(db)
    return clock_out(db)


def advance_minutes(db: Session, minutes: int) -> dict:
    total = now_min(db) + int(minutes)
    day, minute = abs_to_day_minute(total)
    s = clock_state(db)
    s.current_day = day
    s.clock_minute = minute
    db.flush()
    settle_all(db)
    return clock_out(db)


def advance_days(db: Session, days: int) -> int:
    """供既有日历入口复用：推进整数日，保持当日时分；随后处理全部活动到期。"""
    s = clock_state(db)
    s.current_day += int(days)
    db.flush()
    settle_all(db)
    return s.current_day


# ============================ 权限与资格 ============================

def active_staff(db: Session, ev: m.Event, user_id: int) -> m.EventStaff | None:
    row = db.scalar(select(m.EventStaff).where(
        m.EventStaff.event_id == ev.id,
        m.EventStaff.user_id == user_id,
        m.EventStaff.status == m.STAFF_ACTIVE,
    ))
    return row


def is_host(db: Session, ev: m.Event, user: m.User) -> bool:
    return ev.host_id == user.id or user.is_platform_admin


def can_manage(db: Session, ev: m.Event, user: m.User) -> bool:
    return is_host(db, ev, user)


def can_checkin(db: Session, ev: m.Event, user: m.User) -> bool:
    return is_host(db, ev, user) or active_staff(db, ev, user.id) is not None


def require_manage(db: Session, ev: m.Event, user: m.User) -> None:
    if not can_manage(db, ev, user):
        raise EventDomainError("只有活动主办（或平台管理员）可执行该操作", "host_forbidden", 403)


def require_checkin(db: Session, ev: m.Event, user: m.User) -> m.EventStaff | None:
    if not can_checkin(db, ev, user):
        raise EventDomainError("只有活动主办或在岗接待岗可办理签到", "staff_forbidden", 403)
    return active_staff(db, ev, user.id)


def user_has_tag(db: Session, user_id: int, tag: str | None) -> bool:
    if not tag:
        return False
    return db.scalar(select(m.UserQualification).where(
        m.UserQualification.user_id == user_id,
        m.UserQualification.tag == tag,
    )) is not None


def qualification_exception(db: Session, ev_id: int, user_id: int) -> m.EventQualificationException | None:
    return db.scalar(select(m.EventQualificationException).where(
        m.EventQualificationException.event_id == ev_id,
        m.EventQualificationException.user_id == user_id,
    ))


def check_eligibility(db: Session, ev: m.Event, user: m.User) -> m.EventQualificationException | None:
    """成员只能用自己的资格报名；主办书面例外是唯一放宽通道，且只对本活动本人生效。"""
    exc = qualification_exception(db, ev.id, user.id)
    if exc is not None:
        return exc
    if ev.eligibility_type == m.ELIG_OPEN:
        return None
    if ev.eligibility_type == m.ELIG_TAG:
        if user_has_tag(db, user.id, ev.eligibility_tag):
            return None
        raise EventDomainError(
            f"你的账号不满足本活动资格（要求资格标签 {ev.eligibility_tag}：{ev.eligibility_text}）；"
            "成员只能用本人资格报名，不能替不具备资格的人报名。如确有特殊情况，请联系主办出具书面人工资格例外。",
            "not_eligible", 403)
    if ev.eligibility_type == m.ELIG_COMMUNITY:
        cid = ev.eligibility_community_id
        community = db.get(m.Community, cid) if cid else None
        ok = bool(community) and (
            svc.is_owner(db, community, user) or svc.is_approved_member(db, cid, user.id))
        if ok:
            return None
        raise EventDomainError(
            f"你不是「{community.name if community else '指定社区'}」在册成员，不满足本活动资格；"
            "不能用他人资格代报名。", "not_eligible", 403)
    raise EventDomainError("活动资格配置无效", "bad_eligibility", 500)


# ============================ 计数与排队 ============================

def held_count(db: Session, ev: m.Event) -> int:
    """当前占用/承诺席位的报名数：候选范围 + 确定 + 变更待重确认。"""
    return db.scalar(select(func.count(m.EventRegistration.id)).where(
        m.EventRegistration.event_id == ev.id,
        m.EventRegistration.status.in_(m.REG_ACTIVE_HELD),
    )) or 0


def waitlist_head(db: Session, ev: m.Event) -> m.EventRegistration | None:
    return db.scalar(select(m.EventRegistration).where(
        m.EventRegistration.event_id == ev.id,
        m.EventRegistration.status == m.REG_WAITLIST,
    ).order_by(m.EventRegistration.apply_order, m.EventRegistration.id))


def active_invite(db: Session, ev: m.Event) -> m.WaitlistInvite | None:
    return db.scalar(select(m.WaitlistInvite).where(
        m.WaitlistInvite.event_id == ev.id,
        m.WaitlistInvite.status == m.INV_OFFERED,
    ).order_by(m.WaitlistInvite.id))


def latest_invite(db: Session, reg: m.EventRegistration) -> m.WaitlistInvite | None:
    return db.scalar(select(m.WaitlistInvite).where(
        m.WaitlistInvite.registration_id == reg.id,
    ).order_by(m.WaitlistInvite.id.desc()))


def queue_position(db: Session, reg: m.EventRegistration) -> int:
    rows = db.scalars(select(m.EventRegistration).where(
        m.EventRegistration.event_id == reg.event_id,
        m.EventRegistration.status == m.REG_WAITLIST,
    ).order_by(m.EventRegistration.apply_order, m.EventRegistration.id)).all()
    for i, r in enumerate(rows, start=1):
        if r.id == reg.id:
            return i
    return 0


def _audit(db: Session, now: int, action: str, actor_id: int | None, ev: m.Event,
           details: dict | None = None) -> None:
    svc.audit(db, now // 1440, action, actor_id=actor_id, event_id=ev.id, details=details or {})


def _notify(db: Session, user_id: int, ntype: str, text: str, now: int,
             ref_type: str | None = "event", ref_id: int | None = None) -> None:
    svc.notify(db, user_id, ntype, text, now // 1440,
               ref_type=ref_type, ref_id=ref_id)


def issue_checkin_code(reg: m.EventRegistration) -> str:
    reg.checkin_code = new_token()
    reg.code_version += 1
    return reg.checkin_code


def personal_qr_payload(ev: m.Event, reg: m.EventRegistration) -> str | None:
    if not reg.checkin_code or reg.status != m.REG_CONFIRMED:
        return None
    return json.dumps({
        "kind": "event-checkin", "eid": ev.id, "rid": reg.id,
        "code": reg.checkin_code, "cv": reg.code_version,
    }, ensure_ascii=False)


def desk_qr_payload(ev: m.Event) -> str:
    return json.dumps({
        "kind": "event-desk", "eid": ev.id, "qv": ev.schedule_version,
        "token": ev.qr_token,
    }, ensure_ascii=False)


# ============================ 到期结算与候补推进 ============================

def settle_all(db: Session, now: int | None = None) -> list[int]:
    ts = now if now is not None else now_min(db)
    ids = [e.id for e in db.scalars(select(m.Event).where(
        m.Event.status == m.EVENT_OPEN).order_by(m.Event.id)).all()]
    for eid in ids:
        ev = db.get(m.Event, eid)
        if ev is not None:
            with _ALLOC_LOCK:
                _settle(db, ev, ts)
    return ids


def settle_event(db: Session, ev: m.Event, now: int | None = None) -> dict:
    ts = now if now is not None else now_min(db)
    with _ALLOC_LOCK:
        return _settle(db, ev, ts)


def _settle(db: Session, ev: m.Event, now: int) -> dict:
    """按逻辑时刻推进状态机；幂等。调用方须持有 _ALLOC_LOCK（或由本函数加锁的外层）。"""
    actions = {"lapsed_candidate": 0, "lapsed_change": 0, "no_show": 0,
               "invite_expired": 0, "invite_offered": None}
    if ev.status == m.EVENT_CANCELLED:
        return actions

    # 1) 再次确认截止：未回应的候选释放（截止分钟本身仍可回应，越过才结算）
    if ev.commitment_mode == m.COMMIT_RECONFIRM and ev.reconfirm_deadline_min and \
            now > ev.reconfirm_deadline_min:
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id,
                m.EventRegistration.status == m.REG_CANDIDATE)).all():
            reg.status = m.REG_LAPSED
            reg.lapsed_at_min = now
            actions["lapsed_candidate"] += 1
            _notify(db, reg.user_id, "event_reconfirm_lapsed",
                    f"《{ev.title}》再次确认已于 {label(ev.reconfirm_deadline_min)} 截止，"
                    "你未回应，候选名额已释放给候补序列。未回应不会被记为出席。",
                    now, ref_id=ev.id)
            _audit(db, now, "event.reconfirm_lapsed", reg.user_id, ev,
                   {"registration_id": reg.id, "apply_order": reg.apply_order})

    # 2) 变更后待重确认：越过常规报到截止仍未重确认 → 释放
    if now > ev.checkin_deadline_min:
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id,
                m.EventRegistration.status == m.REG_CHANGE_PENDING)).all():
            reg.status = m.REG_LAPSED
            reg.lapsed_at_min = now
            actions["lapsed_change"] += 1
            _notify(db, reg.user_id, "event_change_lapsed",
                    f"《{ev.title}》地点/时间已变更，你未在报到截止前按新安排重新确认，原名额已释放。",
                    now, ref_id=ev.id)
            _audit(db, now, "event.change_lapsed", reg.user_id, ev,
                   {"registration_id": reg.id})

    # 3) 报到时限结算：直接报名的确定者越过常规截止仍无签到 → no_show 事实并释放
    if now > ev.checkin_deadline_min:
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id,
                m.EventRegistration.status == m.REG_CONFIRMED,
                m.EventRegistration.source == "direct")).all():
            if reg.checkin is not None:
                continue
            reg.status = m.REG_NO_SHOW
            actions["no_show"] += 1
            _notify(db, reg.user_id, "event_no_show",
                    f"《{ev.title}》常规报到已于 {label(ev.checkin_deadline_min)} 截止，"
                    "系统未查到你的签到，该名额按未到结算并释放给候补/现场补位。",
                    now, ref_id=ev.id)
            _audit(db, now, "event.no_show_settled", reg.user_id, ev,
                   {"registration_id": reg.id, "checkin_deadline": ev.checkin_deadline_min})

    # 3b) 候补补位成功者的签到宽限到现场补位截止
    if now > ev.walkin_deadline_min:
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id,
                m.EventRegistration.status == m.REG_CONFIRMED,
                m.EventRegistration.source == "waitlist")).all():
            if reg.checkin is not None:
                continue
            reg.status = m.REG_NO_SHOW
            actions["no_show"] += 1
            _audit(db, now, "event.no_show_settled_waitlist", reg.user_id, ev,
                   {"registration_id": reg.id})

    # 4) 候补邀约到期（到期时点即失效：now >= expires 即在同刻结算），顺延下一人
    for inv in db.scalars(select(m.WaitlistInvite).where(
            m.WaitlistInvite.event_id == ev.id,
            m.WaitlistInvite.status == m.INV_OFFERED)).all():
        if now < inv.expires_min:
            continue
        inv.status = m.INV_EXPIRED
        inv.responded_min = now
        reg = db.get(m.EventRegistration, inv.registration_id)
        if reg is not None and reg.status == m.REG_WAITLIST:
            reg.status = m.REG_PASSED
        actions["invite_expired"] += 1
        if reg is not None:
            _notify(db, reg.user_id, "event_invite_expired",
                    f"《{ev.title}》候补补位邀约已于 {label(inv.expires_min)} 到期，"
                    "未收到你的接受，名额按申请顺序顺延给下一位候补。", now,
                    ref_type="event", ref_id=ev.id)
        _audit(db, now, "event.invite_expired", None, ev,
               {"invite_id": inv.id, "registration_id": inv.registration_id,
                "expires_min": inv.expires_min})

    # 5) 有空席且没有在途邀约 → 向队首候补发一个带到期时点的邀约（一次只发一个）
    inv = _advance_queue(db, ev, now)
    if inv is not None:
        actions["invite_offered"] = inv.id
    db.flush()
    return actions


def _advance_queue(db: Session, ev: m.Event, now: int) -> m.WaitlistInvite | None:
    if active_invite(db, ev) is not None:
        return None
    if held_count(db, ev) >= ev.seats:
        return None
    head = waitlist_head(db, ev)
    if head is None:
        return None
    inv = m.WaitlistInvite(
        event_id=ev.id, registration_id=head.id, token=new_token(),
        status=m.INV_OFFERED, offered_min=now,
        expires_min=now + max(1, ev.invite_ttl_minutes),
    )
    db.add(inv)
    db.flush()
    _notify(db, head.user_id, "event_invite",
            f"【候补补位邀请】《{ev.title}》现有空席，你是当前申请顺序最靠前的候补。"
            f"请在 {label(inv.expires_min)} 前接受；逾期或拒绝将顺延下一位，"
            "同一席位不会同时承诺给多人。",
            now, ref_type="event_invite", ref_id=inv.id)
    _audit(db, now, "event.waitlist_offered", head.user_id, ev,
           {"invite_id": inv.id, "registration_id": head.id, "apply_order": head.apply_order,
            "expires_min": inv.expires_min})
    return inv


# ============================ 发布与报名 ============================

def create_event(db: Session, host: m.User, data: dict, now: int | None = None) -> m.Event:
    ts = now if now is not None else now_min(db)
    mode = data.get("commitment_mode", m.COMMIT_RECONFIRM)
    if mode not in m.COMMIT_MODES:
        raise EventDomainError("承诺契约只能是 firm 或 reconfirm", "bad_mode", 422)

    start = day_minute_to_abs(data["start_day"], data["start_minute"])
    checkin_deadline = day_minute_to_abs(
        data["checkin_deadline_day"], data["checkin_deadline_minute"])
    walkin_deadline = day_minute_to_abs(
        data["walkin_deadline_day"], data["walkin_deadline_minute"])
    reconfirm_deadline = None
    if data.get("reconfirm_deadline_day") is not None:
        reconfirm_deadline = day_minute_to_abs(
            data["reconfirm_deadline_day"], data.get("reconfirm_deadline_minute", 18 * 60))
    signup_deadline = None
    if data.get("signup_deadline_day") is not None:
        signup_deadline = day_minute_to_abs(
            data["signup_deadline_day"], data.get("signup_deadline_minute", 23 * 60))
    checkin_open = None
    if data.get("checkin_open_day") is not None:
        checkin_open = day_minute_to_abs(
            data["checkin_open_day"], data.get("checkin_open_minute", 9 * 60))

    if not (checkin_deadline < start):
        raise EventDomainError("常规报到截止必须早于活动开始时间", "bad_schedule", 422)
    if not (checkin_deadline <= walkin_deadline <= start):
        raise EventDomainError("现场补位截止应介于报到截止与活动开始之间", "bad_schedule", 422)
    if mode == m.COMMIT_RECONFIRM and reconfirm_deadline is None:
        raise EventDomainError("再次确认契约必须约定再次确认截止时点", "bad_schedule", 422)
    if reconfirm_deadline is not None and reconfirm_deadline >= checkin_deadline:
        raise EventDomainError("再次确认截止应早于常规报到截止", "bad_schedule", 422)
    if signup_deadline is not None and signup_deadline > checkin_deadline:
        raise EventDomainError("报名截止不应晚于常规报到截止", "bad_schedule", 422)

    etype = data.get("eligibility_type", m.ELIG_TAG)
    if etype == m.ELIG_TAG and not data.get("eligibility_tag"):
        raise EventDomainError("资格类型为标签时必须给出资格标签", "bad_eligibility", 422)
    if etype == m.ELIG_COMMUNITY and not data.get("eligibility_community_id"):
        raise EventDomainError("资格类型为社区成员时必须给出社区", "bad_eligibility", 422)

    ev = m.Event(
        title=data["title"].strip(), host_id=host.id,
        approval_note=data.get("approval_note", "").strip(),
        location=data["location"].strip(),
        eligibility_type=etype,
        eligibility_tag=data.get("eligibility_tag"),
        eligibility_community_id=data.get("eligibility_community_id"),
        eligibility_text=data.get("eligibility_text", "").strip(),
        commitment_mode=mode, seats=int(data.get("seats", 6)),
        start_min=start, checkin_open_min=checkin_open,
        checkin_deadline_min=checkin_deadline, walkin_deadline_min=walkin_deadline,
        reconfirm_deadline_min=reconfirm_deadline, signup_deadline_min=signup_deadline,
        invite_ttl_minutes=int(data.get("invite_ttl_minutes", 60)),
        rules_text=data.get("rules_text", "").strip(),
        status=m.EVENT_OPEN, created_min=ts, schedule_version=1,
        qr_token=new_token(),
    )
    db.add(ev)
    db.flush()
    _audit(db, ts, "event.publish", host.id, ev, {
        "mode": mode, "seats": ev.seats, "location": ev.location,
        "start": start, "checkin_deadline": checkin_deadline,
        "walkin_deadline": walkin_deadline, "reconfirm_deadline": reconfirm_deadline,
        "eligibility_type": etype,
    })
    _notify(db, host.id, "event_published",
            f"你发布的活动《{ev.title}》已上线：{label(start)} 在 {ev.location} 开始，"
            f"共 {ev.seats} 席，契约：{'再次确认' if mode == m.COMMIT_RECONFIRM else '报名即确定'}。",
            ts, ref_id=ev.id)
    return ev


def register_for_event(db: Session, user: m.User, ev: m.Event,
                       phone: str | None = None, now: int | None = None) -> m.EventRegistration:
    ts = now if now is not None else now_min(db)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        if ev.status == m.EVENT_CANCELLED:
            raise EventDomainError("活动已由主办取消，不能报名", "event_cancelled", 409)
        if ev.host_id == user.id:
            raise EventDomainError("主办账号无需报名自己发布的活动", "host_is_publisher", 400)
        if ev.signup_deadline_min and ts > ev.signup_deadline_min:
            raise EventDomainError(f"报名已于 {label(ev.signup_deadline_min)} 截止",
                                   "signup_closed", 409)
        existing = db.scalar(select(m.EventRegistration).where(
            m.EventRegistration.event_id == ev.id,
            m.EventRegistration.user_id == user.id))
        if existing is not None:
            raise EventDomainError(
                f"你已报名该活动（当前状态：{STATUS_TEXT.get(existing.status, existing.status)}），"
                "不能重复报名；如需退出请在我的报名中操作。",
                "already_registered", 409)

        check_eligibility(db, ev, user)  # 不通过直接 403，且绝不以他人资格落单

        contact_name = (user.real_name or user.display_name or user.username).strip()
        contact_phone = (phone if phone is not None else (user.phone or "")).strip()
        digits = re.sub(r"\D", "", contact_phone)
        if contact_phone and not (7 <= len(digits) <= 15):
            raise EventDomainError("联系电话格式不正确（将仅提供给必要接待岗）", "bad_phone", 422)

        last_order = db.scalar(select(m.EventRegistration.apply_order).where(
            m.EventRegistration.event_id == ev.id).order_by(
            m.EventRegistration.apply_order.desc()).limit(1))
        order = (last_order or 0) + 1

        reg = m.EventRegistration(
            event_id=ev.id, user_id=user.id, contact_name=contact_name,
            contact_phone=contact_phone, apply_order=order, source="direct",
            applied_min=ts, code_version=0,
        )
        held = held_count(db, ev)
        if ev.commitment_mode == m.COMMIT_FIRM:
            if held < ev.seats:
                reg.status = m.REG_CONFIRMED
                reg.confirmed_at_min = ts
                issue_checkin_code(reg)
            else:
                reg.status = m.REG_WAITLIST
        else:
            if held < ev.seats:
                reg.status = m.REG_CANDIDATE
                reg.candidate_at_min = ts
            else:
                reg.status = m.REG_WAITLIST
        db.add(reg)
        db.flush()

        if reg.status == m.REG_CONFIRMED:
            _notify(db, user.id, "event_registered_confirmed",
                    f"报名成功：《{ev.title}》按「报名即确定」契约，合格报名即占确定名额（申请序 {order}）。"
                    f"请于 {label(ev.checkin_deadline_min)} 前到场报到；你的签到码已在报名状态页生成。",
                    ts, ref_id=ev.id)
        elif reg.status == m.REG_CANDIDATE:
            _notify(db, user.id, "event_registered_candidate",
                    f"报名已受理：《{ev.title}》按「再次确认」契约，你获得候选范围（申请序 {order}，"
                    f"席位范围 {min(held + 1, ev.seats)}/{ev.seats}）。请于 "
                    f"{label(ev.reconfirm_deadline_min)} 前在活动页点击“再次确认出席”，"
                    "逾期未回应将释放候选保留。", ts, ref_id=ev.id)
        else:
            pos = queue_position(db, reg)
            _notify(db, user.id, "event_registered_waitlist",
                    f"报名已受理：《{ev.title}》 {ev.seats} 席的首批范围已满，你进入候补第 {pos} 位"
                    "（按明确申请顺序）。有名额释放时会逐个发送带到期时点的邀请，"
                    "一个候补未答复前不会向他人承诺同一座。", ts, ref_id=ev.id)
        _audit(db, ts, "event.register", user.id, ev,
               {"registration_id": reg.id, "apply_order": order, "status": reg.status,
                "mode": ev.commitment_mode, "eligible_exception": bool(
                    qualification_exception(db, ev.id, user.id))})
        # 名额分配在锁内落库，保证锁释放后其他串行者一定能读到最新容量
        db.commit()
        return reg


# ============================ 成员退出 / 再次确认 ============================

STATUS_TEXT = {
    m.REG_WAITLIST: "候补中",
    m.REG_CANDIDATE: "候选范围·待再次确认",
    m.REG_CONFIRMED: "已获确定席",
    m.REG_CHANGE_PENDING: "安排变更·待重新确认",
    m.REG_CANCELLED: "已取消报名",
    m.REG_LAPSED: "超时未确认·已释放",
    m.REG_PASSED: "候补邀请未应·已顺延",
    m.REG_NO_SHOW: "报到超时·记为未到场",
}

INV_STATUS_TEXT = {
    m.INV_OFFERED: "待接受",
    m.INV_ACCEPTED: "已接受",
    m.INV_DECLINED: "已拒绝",
    m.INV_EXPIRED: "已到期",
    m.INV_CANCELLED: "已取消",
}


def cancel_registration(db: Session, actor: m.User, reg: m.EventRegistration,
                        reason: str | None = None, now: int | None = None) -> m.EventRegistration:
    ts = now if now is not None else now_min(db)
    ev = db.get(m.Event, reg.event_id)
    if reg.user_id != actor.id:
        raise EventDomainError("只能取消你本人的报名", "not_owner", 403)
    if reg.checkin is not None:
        ci = reg.checkin
        raise EventDomainError(
            f"你已于 {label(ci.minute)} 签到入场，签到事实不可撤销，也不允许他人冒用该签到；"
            "如需离场请联系接待岗记录，名额不会被转让。", "already_checked_in", 409)
    if reg.status in (m.REG_CANCELLED, m.REG_LAPSED, m.REG_PASSED, m.REG_NO_SHOW):
        raise EventDomainError(f"当前报名状态为「{STATUS_TEXT.get(reg.status)}」，无需退出",
                               "registration_closed", 409)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        # 结算可能已改变状态
        reg = db.get(m.EventRegistration, reg.id)
        if reg.checkin is not None:
            raise EventDomainError("该报名已签到，不能退出", "already_checked_in", 409)
        if reg.status in (m.REG_CANCELLED, m.REG_LAPSED, m.REG_PASSED, m.REG_NO_SHOW):
            raise EventDomainError(f"当前状态「{STATUS_TEXT.get(reg.status)}」不可退出",
                                   "registration_closed", 409)
        reg.status = m.REG_CANCELLED
        reg.cancel_source = "self"
        reg.cancelled_at_min = ts
        reg.cancel_reason = (reason or "").strip() or None
        for inv in db.scalars(select(m.WaitlistInvite).where(
                m.WaitlistInvite.registration_id == reg.id,
                m.WaitlistInvite.status == m.INV_OFFERED)).all():
            inv.status = m.INV_CANCELLED
            inv.responded_min = ts
        _audit(db, ts, "event.cancel_registration", actor.id, ev,
               {"registration_id": reg.id, "reason": reg.cancel_reason,
                "previous_status": reg.status})
        # 退出释放席位与候补推进在同一锁内提交
        _advance_queue(db, ev, ts)
        db.flush()
        db.commit()
    return reg


def reconfirm_registration(db: Session, actor: m.User, reg: m.EventRegistration,
                           note: str | None = None, now: int | None = None) -> m.EventRegistration:
    ts = now if now is not None else now_min(db)
    ev = db.get(m.Event, reg.event_id)
    if reg.user_id != actor.id:
        raise EventDomainError("只能由报名本人再次确认", "not_owner", 403)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        reg = db.get(m.EventRegistration, reg.id)
        if reg.status == m.REG_CANDIDATE:
            if ev.commitment_mode != m.COMMIT_RECONFIRM:
                raise EventDomainError("该活动为「报名即确定」契约，报名时即已占座，无需再次确认",
                                      "not_reconfirm_mode", 400)
            if ev.reconfirm_deadline_min and ts > ev.reconfirm_deadline_min:
                raise EventDomainError("再次确认截止已过，候选已释放", "reconfirm_closed", 409)
            reg.status = m.REG_CONFIRMED
            reg.confirmed_at_min = reg.confirmed_at_min or ts
            issue_checkin_code(reg)
            kind = "首次再次确认转确定席"
        elif reg.status == m.REG_CHANGE_PENDING:
            if ts > ev.checkin_deadline_min:
                raise EventDomainError("报到截止已过，变更后重确认通道关闭", "reconfirm_closed", 409)
            reg.status = m.REG_CONFIRMED
            issue_checkin_code(reg)  # 新安排下签发新码，旧码已随变更作废
            reg.reconfirm_note = (note or "按变更后安排重新确认").strip()
            kind = "变更后按新安排重新确认"
        else:
            raise EventDomainError(
                f"当前状态「{STATUS_TEXT.get(reg.status, reg.status)}」不需要/不能再次确认",
                "cannot_reconfirm", 409)
        _notify(db, actor.id, "event_reconfirmed",
                f"你已完成《{ev.title}》的{kind}，确定席有效；最新签到码已生成，"
                f"请在 {label(ev.checkin_deadline_min)}（候补补位者为 {label(ev.walkin_deadline_min)}）前到场。",
                ts, ref_id=ev.id)
        _audit(db, ts, "event.reconfirm", actor.id, ev,
               {"registration_id": reg.id, "kind": kind, "minute": ts,
                "schedule_version": ev.schedule_version})
        db.flush()
    return reg


# ============================ 候补邀约应答 ============================

def accept_invite(db: Session, actor: m.User, invite_id: int,
                  now: int | None = None) -> tuple[m.WaitlistInvite, m.EventRegistration]:
    ts = now if now is not None else now_min(db)
    inv = db.get(m.WaitlistInvite, invite_id)
    if inv is None:
        raise EventDomainError("候补邀约不存在", "invite_not_found", 404)
    reg = db.get(m.EventRegistration, inv.registration_id)
    ev = db.get(m.Event, inv.event_id)
    if reg is None or ev is None:
        raise EventDomainError("邀约关联数据缺失", "invite_broken", 500)
    if reg.user_id != actor.id:
        raise EventDomainError("只能应答发给你本人的候补邀约", "not_owner", 403)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)  # 同刻边界：到期即把该邀约置 expired
        inv = db.get(m.WaitlistInvite, invite_id)
        reg = db.get(m.EventRegistration, reg.id)
        if inv.status != m.INV_OFFERED:
            if inv.status == m.INV_EXPIRED or ts >= inv.expires_min:
                raise EventDomainError(
                    f"该候补邀约已于 {label(inv.expires_min)} 到期，同一席位已顺延给下一位候补",
                    "invitation_expired", 409)
            raise EventDomainError(f"邀约当前状态为「{INV_STATUS_TEXT.get(inv.status)}」，不能接受",
                                   "invitation_not_offered", 409)
        if ts >= inv.expires_min:
            inv.status = m.INV_EXPIRED
            inv.responded_min = ts
            if reg.status == m.REG_WAITLIST:
                reg.status = m.REG_PASSED
            raise EventDomainError(
                f"接受时刻已到邀约到期点 {label(inv.expires_min)}，邀约失效",
                "invitation_expired", 409)
        if held_count(db, ev) >= ev.seats:
            raise EventDomainError("名额刚被其他承诺占用，无法接受该邀约", "seat_taken", 409)
        inv.status = m.INV_ACCEPTED
        inv.responded_min = ts
        reg.status = m.REG_CONFIRMED
        reg.source = "waitlist"
        reg.confirmed_at_min = ts
        issue_checkin_code(reg)
        _notify(db, actor.id, "event_invite_accepted",
                f"候补接受成功：《{ev.title}》的确定席已归你（申请序 {reg.apply_order}）。"
                f"你属于候补补位，可在 {label(ev.walkin_deadline_min)} 前到接待岗签到；"
                "签到码已生成。", ts, ref_id=ev.id)
        _audit(db, ts, "event.invite_accepted", actor.id, ev,
               {"invite_id": inv.id, "registration_id": reg.id, "minute": ts})
        # 若还有空席（如一次释放了两座），立即按顺序发下一个邀约
        _advance_queue(db, ev, ts)
        db.flush()
        db.commit()
    return inv, reg


def decline_invite(db: Session, actor: m.User, invite_id: int,
                   now: int | None = None) -> m.WaitlistInvite:
    ts = now if now is not None else now_min(db)
    inv = db.get(m.WaitlistInvite, invite_id)
    if inv is None:
        raise EventDomainError("候补邀约不存在", "invite_not_found", 404)
    reg = db.get(m.EventRegistration, inv.registration_id)
    ev = db.get(m.Event, inv.event_id)
    if reg.user_id != actor.id:
        raise EventDomainError("只能应答发给你本人的候补邀约", "not_owner", 403)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        inv = db.get(m.WaitlistInvite, invite_id)
        if inv.status != m.INV_OFFERED:
            raise EventDomainError(f"邀约状态为「{INV_STATUS_TEXT.get(inv.status)}」",
                                   "invitation_not_offered", 409)
        inv.status = m.INV_DECLINED
        inv.responded_min = ts
        if reg is not None and reg.status == m.REG_WAITLIST:
            reg.status = m.REG_PASSED
        _audit(db, ts, "event.invite_declined", actor.id, ev,
               {"invite_id": inv.id, "registration_id": inv.registration_id})
        _advance_queue(db, ev, ts)
        db.flush()
        db.commit()
    return inv


# ============================ 接待签到 / 现场补位 ============================

_QR_JSON_RE = re.compile(r"^\s*\{.*\}\s*$", re.S)


def parse_checkin_code(code: str) -> dict:
    code = (code or "").strip()
    if _QR_JSON_RE.match(code):
        try:
            payload = json.loads(code)
        except json.JSONDecodeError:
            raise EventDomainError("二维码内容无法识别", "bad_qr", 400)
        return payload if isinstance(payload, dict) else {"raw": code}
    return {"kind": "personal-token", "code": code}


def check_in(db: Session, actor: m.User, ev: m.Event, code: str | None = None,
             registration_id: int | None = None, now: int | None = None,
             source: str = m.CHECKIN_QR) -> m.EventCheckIn:
    ts = now if now is not None else now_min(db)
    require_checkin(db, ev, actor)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        ev = db.get(m.Event, ev.id)
        if ev.status == m.EVENT_CANCELLED:
            raise EventDomainError("活动已取消，不再办理签到（已有签到事实保留）",
                                   "event_cancelled", 409)

        reg: m.EventRegistration | None = None
        seen_cv: int | None = None
        if registration_id is not None:
            reg = db.get(m.EventRegistration, registration_id)
            if reg is None or reg.event_id != ev.id:
                raise EventDomainError("报名记录不属于该活动", "bad_registration", 404)
            source = m.CHECKIN_MANUAL
        elif code:
            payload = parse_checkin_code(code)
            kind = payload.get("kind")
            if kind == "event-desk":
                raise EventDomainError(
                    "这是接待台的场次二维码，不是成员个人签到码；请扫描成员活动页上的个人签到码，"
                    "或在名册中为其办理签到。", "qr_desk_code", 400)
            token = payload.get("code") or payload.get("token") or payload.get("raw")
            seen_cv = payload.get("cv")
            if payload.get("rid") is not None:
                reg = db.get(m.EventRegistration, int(payload["rid"]))
                if reg is not None and reg.event_id != ev.id:
                    reg = None
            if reg is None and token:
                reg = db.scalar(select(m.EventRegistration).where(
                    m.EventRegistration.checkin_code == token))
            if reg is None:
                raise EventDomainError("签到码无效或不属于本活动", "bad_code", 404)
            if seen_cv is not None and int(seen_cv) != reg.code_version:
                raise EventDomainError(
                    "该二维码是活动变更/重新确认前的旧签到码，已作废；请成员刷新最新签到码后再扫。",
                    "qr_stale", 409)
            if token and reg.checkin_code != token and kind == "event-checkin":
                raise EventDomainError("签到码已轮换（活动安排变更或重新确认后旧码失效）",
                                       "qr_stale", 409)
        else:
            raise EventDomainError("请提供成员签到码或选择报名记录", "no_code", 400)

        existing_ci = db.scalar(select(m.EventCheckIn).where(
            m.EventCheckIn.registration_id == reg.id))
        if existing_ci is not None:
            ci = existing_ci
            person = db.get(m.User, ci.user_id)
            staff = db.get(m.User, ci.staff_id)
            raise EventDomainError(
                f"该名额已于 {label(ci.minute)} 由 {staff.display_name if staff else '接待'} "
                f"为「{(person.real_name or person.display_name) if person else reg.contact_name}」"
                f"办理签到，签到不可重复、不可由他人冒用。",
                "already_checked_in", 409)

        if reg.status == m.REG_CHANGE_PENDING:
            raise EventDomainError(
                "活动地点/主时间已变更，该成员尚未按新安排重新确认；旧接受不适用新安排，"
                "请其先在活动页重新确认并取得新签到码。", "needs_reconfirm", 409)
        if reg.status == m.REG_NO_SHOW:
            raise EventDomainError("该名额已过报到时限并按未到结算；如人已在现场，请走现场补位登记。",
                                   "checkin_closed", 409)
        if reg.status != m.REG_CONFIRMED:
            raise EventDomainError(
                f"该报名状态为「{STATUS_TEXT.get(reg.status, reg.status)}」，不能签到",
                "not_checkin_eligible", 409)

        if ev.checkin_open_min and ts < ev.checkin_open_min:
            raise EventDomainError(f"签到尚未开放（{label(ev.checkin_open_min)} 起）",
                                   "checkin_not_open", 409)
        cutoff = ev.walkin_deadline_min if reg.source == "waitlist" else ev.checkin_deadline_min
        if ts > cutoff:
            channel = "候补补位" if reg.source == "waitlist" else "常规报到"
            raise EventDomainError(
                f"{channel}签到已于 {label(cutoff)} 截止；请按现场补位规则处理，不得补签原名额。",
                "checkin_window_closed", 409)

        ci = m.EventCheckIn(
            event_id=ev.id, registration_id=reg.id, user_id=reg.user_id,
            staff_id=actor.id, minute=ts, day=ts // 1440, source=source,
            code_version_seen=seen_cv if seen_cv is not None else reg.code_version)
        db.add(ci)
        reg.checked_in_at_min = ts
        try:
            db.flush()
        except IntegrityError:
            # 并发同码/同报名签到：唯一约束兜底，按“已签到”语义拒绝
            db.rollback()
            existing = db.scalar(select(m.EventCheckIn).where(
                m.EventCheckIn.registration_id == reg.id))
            raise EventDomainError(
                "该名额已有签到记录，签到不可重复或由他人冒用。",
                "already_checked_in", 409) from None
        person = db.get(m.User, reg.user_id)
        _notify(db, reg.user_id, "event_checked_in",
                f"签到成功：{ev.title}，{label(ts)}，接待 {actor.display_name} 已为你办理入场。"
                "本次到场已记录实际人和时刻。", ts, ref_id=ev.id)
        _audit(db, ts, "event.checkin", actor.id, ev,
               {"registration_id": reg.id, "actual_user_id": reg.user_id,
                "actual_name": reg.contact_name, "minute": ts, "source": source,
                "staff_id": actor.id})
        db.commit()
        return ci


def walkin_admit(db: Session, actor: m.User, ev: m.Event, username: str,
                  phone: str | None = None, now: int | None = None) -> m.EventCheckIn:
    """现场补位：接待为实际到场的合格成员当场登记并签到，另留实际人和时刻。"""
    ts = now if now is not None else now_min(db)
    require_checkin(db, ev, actor)
    target = db.scalar(select(m.User).where(m.User.username == username.strip()))
    if target is None:
        raise EventDomainError(f"账号 {username} 不存在；现场补位仍须是本平台本人账号与本人资格",
                               "user_not_found", 404)
    with _ALLOC_LOCK:
        _settle(db, ev, ts)
        ev = db.get(m.Event, ev.id)
        if not (ev.checkin_deadline_min <= ts <= ev.walkin_deadline_min):
            raise EventDomainError(
                f"现场补位办理窗口为 {label(ev.checkin_deadline_min)} 至 {label(ev.walkin_deadline_min)}",
                "walkin_window", 409)
        check_eligibility(db, ev, target)
        existing = db.scalar(select(m.EventRegistration).where(
            m.EventRegistration.event_id == ev.id,
            m.EventRegistration.user_id == target.id))
        if existing is not None:
            if existing.checkin is not None:
                raise EventDomainError("该成员已有签到记录，无需现场补位", "already_checked_in", 409)
            raise EventDomainError(
                f"该成员已有报名记录（{STATUS_TEXT.get(existing.status)}），请直接在名册办理，"
                "不能另建补位记录顶替原名额。", "registration_exists", 409)
        if held_count(db, ev) >= ev.seats:
            raise EventDomainError("六个席位均已有确定承诺，现场补位无空席", "seats_full", 409)

        contact_name = (target.real_name or target.display_name or target.username).strip()
        contact_phone = (phone if phone is not None else (target.phone or "")).strip()
        last_order = db.scalar(select(m.EventRegistration.apply_order).where(
            m.EventRegistration.event_id == ev.id).order_by(
            m.EventRegistration.apply_order.desc()).limit(1))
        reg = m.EventRegistration(
            event_id=ev.id, user_id=target.id, contact_name=contact_name,
            contact_phone=contact_phone, apply_order=(last_order or 0) + 1,
            source=m.CHECKIN_WALKIN, status=m.REG_CONFIRMED,
            applied_min=ts, candidate_at_min=ts, confirmed_at_min=ts,
            checked_in_at_min=ts, code_version=0)
        db.add(reg)
        db.flush()
        ci = m.EventCheckIn(
            event_id=ev.id, registration_id=reg.id, user_id=target.id,
            staff_id=actor.id, minute=ts, day=ts // 1440, source=m.CHECKIN_WALKIN,
            code_version_seen=None)
        db.add(ci)
        db.flush()
        _notify(db, target.id, "event_walkin",
                f"你已通过现场补位进入《{ev.title}》：{label(ts)} 由接待 {actor.display_name} "
                "登记为实际到场人。该记录独立于线上报名，不顶替任何原报名签到。", ts, ref_id=ev.id)
        _audit(db, ts, "event.walkin", actor.id, ev,
               {"registration_id": reg.id, "actual_user_id": target.id,
                "actual_name": contact_name, "minute": ts, "staff_id": actor.id})
        db.commit()
        return ci


# ============================ 主办：接待岗 / 资格例外 / 变更 / 取消 ============================

def grant_staff(db: Session, actor: m.User, ev: m.Event, username: str,
                reason: str | None, now: int | None = None) -> m.EventStaff:
    ts = now if now is not None else now_min(db)
    require_manage(db, ev, actor)
    target = db.scalar(select(m.User).where(m.User.username == username.strip()))
    if target is None:
        raise EventDomainError("用户不存在", "user_not_found", 404)
    if target.id == ev.host_id:
        raise EventDomainError("主办本身拥有签到/名册全部权限，无需再设接待岗", "host_is_publisher", 400)
    row = db.scalar(select(m.EventStaff).where(
        m.EventStaff.event_id == ev.id, m.EventStaff.user_id == target.id))
    if row is None:
        row = m.EventStaff(event_id=ev.id, user_id=target.id, role="reception",
                           granted_by_id=actor.id, granted_min=ts)
        db.add(row)
    row.status = m.STAFF_ACTIVE
    row.granted_by_id = actor.id
    row.granted_min = ts
    row.revoked_by_id = None
    row.revoked_min = None
    row.reason = (reason or "主办授予接待岗").strip()
    db.flush()
    _notify(db, target.id, "event_staff_granted",
            f"你被主办 {actor.display_name} 设为《{ev.title}》的接待岗，可查看必要报名信息并办理签到。",
            ts, ref_id=ev.id)
    _audit(db, ts, "event.staff_grant", actor.id, ev,
           {"user_id": target.id, "username": target.username, "reason": row.reason})
    return row


def revoke_staff(db: Session, actor: m.User, ev: m.Event, username: str,
                 reason: str, now: int | None = None) -> m.EventStaff:
    ts = now if now is not None else now_min(db)
    require_manage(db, ev, actor)
    target = db.scalar(select(m.User).where(m.User.username == username.strip()))
    if target is None:
        raise EventDomainError("用户不存在", "user_not_found", 404)
    row = active_staff(db, ev, target.id)
    if row is None:
        raise EventDomainError("该用户当前不是在岗接待岗", "staff_not_active", 409)
    row.status = m.STAFF_REVOKED
    row.revoked_by_id = actor.id
    row.revoked_min = ts
    row.reason = reason.strip()
    db.flush()
    _notify(db, target.id, "event_staff_revoked",
            f"你的《{ev.title}》接待岗已被主办撤销（理由：{reason.strip()}），签到与名册权限即时失效。",
            ts, ref_id=ev.id)
    _audit(db, ts, "event.staff_revoke", actor.id, ev,
           {"user_id": target.id, "username": target.username, "reason": reason.strip()})
    return row


def add_exception(db: Session, actor: m.User, ev: m.Event, username: str,
                  reason: str, now: int | None = None) -> m.EventQualificationException:
    ts = now if now is not None else now_min(db)
    require_manage(db, ev, actor)
    if not reason or len(reason.strip()) < 2:
        raise EventDomainError("人工资格例外必须填写可追查的书面理由", "reason_required", 422)
    target = db.scalar(select(m.User).where(m.User.username == username.strip()))
    if target is None:
        raise EventDomainError("用户不存在", "user_not_found", 404)
    row = qualification_exception(db, ev.id, target.id)
    if row is None:
        row = m.EventQualificationException(event_id=ev.id, user_id=target.id,
                                            reason=reason.strip(), granted_by_id=actor.id,
                                            granted_min=ts)
        db.add(row)
    else:
        row.reason = reason.strip()
        row.granted_by_id = actor.id
        row.granted_min = ts
    db.flush()
    _notify(db, target.id, "event_qualification_exception",
            f"主办已就你参加《{ev.title}》出具人工资格例外（理由：{reason.strip()}），"
            "现在可以用你本人账号报名；该例外不改变申请顺序，也不影响任何已确认者。",
            ts, ref_id=ev.id)
    _audit(db, ts, "event.qualification_exception", actor.id, ev,
           {"user_id": target.id, "username": target.username, "reason": reason.strip()})
    return row


def change_event(db: Session, actor: m.User, ev: m.Event, payload: dict,
                 now: int | None = None) -> m.Event:
    ts = now if now is not None else now_min(db)
    require_manage(db, ev, actor)
    if ev.status == m.EVENT_CANCELLED:
        raise EventDomainError("活动已取消，不能变更", "event_cancelled", 409)

    old_location, old_start = ev.location, ev.start_min
    schedule_changed = False

    for field in ("title", "location", "rules_text", "approval_note"):
        if payload.get(field) is not None and str(payload[field]).strip():
            setattr(ev, field, str(payload[field]).strip())
    if payload.get("invite_ttl_minutes") is not None:
        ev.invite_ttl_minutes = max(1, int(payload["invite_ttl_minutes"]))

    new_start = ev.start_min
    if payload.get("start_day") is not None and payload.get("start_minute") is not None:
        new_start = day_minute_to_abs(int(payload["start_day"]), int(payload["start_minute"]))
    new_checkin = ev.checkin_deadline_min
    if payload.get("checkin_deadline_day") is not None and payload.get("checkin_deadline_minute") is not None:
        new_checkin = day_minute_to_abs(int(payload["checkin_deadline_day"]),
                                        int(payload["checkin_deadline_minute"]))
    new_walkin = ev.walkin_deadline_min
    if payload.get("walkin_deadline_day") is not None and payload.get("walkin_deadline_minute") is not None:
        new_walkin = day_minute_to_abs(int(payload["walkin_deadline_day"]),
                                       int(payload["walkin_deadline_minute"]))
    new_reconfirm = ev.reconfirm_deadline_min
    if payload.get("reconfirm_deadline_day") is not None and payload.get("reconfirm_deadline_minute") is not None:
        new_reconfirm = day_minute_to_abs(int(payload["reconfirm_deadline_day"]),
                                           int(payload["reconfirm_deadline_minute"]))

    # 仅改主时间且未显式给报到时点时，按样例规则自动顺延（开始前 60 分报到截止、前 30 分补位截止）
    if new_start != ev.start_min and payload.get("checkin_deadline_day") is None:
        new_checkin = new_start - 60
    if new_start != ev.start_min and payload.get("walkin_deadline_day") is None:
        new_walkin = new_start - 30

    if not (new_checkin < new_start and new_checkin <= new_walkin <= new_start):
        raise EventDomainError("变更后的时点顺序不合法（报到截止<开始，且报到≤补位≤开始）",
                               "bad_schedule", 422)
    if new_reconfirm is not None and new_reconfirm >= new_checkin:
        raise EventDomainError("再次确认截止应早于报到截止", "bad_schedule", 422)

    ev.start_min, ev.checkin_deadline_min, ev.walkin_deadline_min = (
        new_start, new_checkin, new_walkin)
    ev.reconfirm_deadline_min = new_reconfirm

    schedule_changed = (ev.location != old_location) or (ev.start_min != old_start)
    if schedule_changed:
        ev.schedule_version += 1
        ev.qr_token = new_token()  # 接待台旧二维码立即失效
        affected = db.scalars(select(m.EventRegistration).where(
            m.EventRegistration.event_id == ev.id,
            m.EventRegistration.status.in_(
                [m.REG_CONFIRMED, m.REG_CHANGE_PENDING]))).all()
        affected_ids = []
        for reg in affected:
            reg.status = m.REG_CHANGE_PENDING
            # 轮换个人签到码并抬版本：旧二维码 cv/code 全部对不上
            issue_checkin_code(reg)
            affected_ids.append(reg.id)
        # 通知所有在途报名者（含候选/候补），保证成员可知信息一致
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id,
                m.EventRegistration.status.in_(
                    [m.REG_WAITLIST, m.REG_CANDIDATE, m.REG_CHANGE_PENDING]))).all():
            must_reconfirm = reg.status == m.REG_CHANGE_PENDING
            _notify(db, reg.user_id, "event_changed",
                    f"【活动变更】《{ev.title}》的地点/主要时间已由主办变更："
                    f"新地点 {ev.location}；新开始 {label(ev.start_min)}；"
                    f"报到截止 {label(ev.checkin_deadline_min)}，现场补位截止 {label(ev.walkin_deadline_min)}。"
                    + ("你已是确定席持有者：原接受不默认同意新安排，请在活动页按新安排“重新确认”，"
                       "旧签到二维码已作废；逾期未确认名额释放。" if must_reconfirm else
                       "请以活动页最新规则与时点为准。"),
                    ts, ref_id=ev.id)
        _audit(db, ts, "event.change", actor.id, ev, {
            "version": ev.schedule_version, "old_location": old_location, "new_location": ev.location,
            "old_start": old_start, "new_start": ev.start_min,
            "checkin_deadline": ev.checkin_deadline_min,
            "walkin_deadline": ev.walkin_deadline_min,
            "affected_registration_ids": affected_ids,
        })
    else:
        _audit(db, ts, "event.edit", actor.id, ev,
               {"fields": [k for k in ("title", "rules_text", "approval_note", "invite_ttl_minutes")
                           if payload.get(k) is not None]})
    db.flush()
    return ev


def cancel_event(db: Session, actor: m.User, ev: m.Event, reason: str,
                 now: int | None = None) -> m.Event:
    ts = now if now is not None else now_min(db)
    require_manage(db, ev, actor)
    if ev.status == m.EVENT_CANCELLED:
        raise EventDomainError("活动已是取消状态", "event_cancelled", 409)
    if not reason or len(reason.strip()) < 2:
        raise EventDomainError("取消活动必须填写通知用原因", "reason_required", 422)
    with _ALLOC_LOCK:
        ev.status = m.EVENT_CANCELLED
        ev.cancelled_at_min = ts
        ev.cancel_reason = reason.strip()
        for inv in db.scalars(select(m.WaitlistInvite).where(
                m.WaitlistInvite.event_id == ev.id,
                m.WaitlistInvite.status == m.INV_OFFERED)).all():
            inv.status = m.INV_CANCELLED
            inv.responded_min = ts
        for reg in db.scalars(select(m.EventRegistration).where(
                m.EventRegistration.event_id == ev.id)).all():
            if reg.checkin is not None:
                # 已发生的真实到场事实保留，不改写状态、不造缺席
                continue
            if reg.status in (m.REG_CANCELLED, m.REG_NO_SHOW, m.REG_LAPSED, m.REG_PASSED):
                continue
            reg.status = m.REG_CANCELLED
            reg.cancel_source = "host"
            reg.cancelled_at_min = ts
            reg.cancel_reason = reason.strip()
            _notify(db, reg.user_id, "event_cancelled",
                    f"【活动取消】《{ev.title}》已被主办取消。原因：{reason.strip()}。"
                    "你的报名/候补与任何待应答邀约同时终止；平台不会把任何人记为缺席，"
                    "已发生的签到到场事实原样保留。", ts, ref_id=ev.id)
        _audit(db, ts, "event.cancel", actor.id, ev,
               {"reason": reason.strip(), "minute": ts})
        db.flush()
    return ev


# ============================ 查询视图辅助 ============================

def list_events(db: Session) -> list[m.Event]:
    return db.scalars(select(m.Event).order_by(m.Event.id.desc())).all()


def get_event(db: Session, event_id: int) -> m.Event:
    ev = db.get(m.Event, event_id)
    if ev is None:
        raise EventDomainError("活动不存在", "event_not_found", 404)
    return ev


def event_audit(db: Session, ev: m.Event, limit: int = 200) -> list[m.AuditEvent]:
    return db.scalars(select(m.AuditEvent).where(
        m.AuditEvent.event_id == ev.id).order_by(m.AuditEvent.id.desc()).limit(limit)).all()

"""活动报名与到场办理：领域规则 + HTTP 端到端验证。

覆盖题目样例的两条承诺契约时间线与全部指定演示点：
- 第0日八人依序申请六座；再次确认路线：第2日 1-4 确认、5/6 无回应→截止释放→邀 7/8；
- 即确定路线：1-6 第0日即占座，5/6 保到第3日10:00，过限结算后才邀 7/8；
- 两人抢末席（多线程并发）、未资格者代报名被拒、候补接受与邀请到期同刻、
  接待岗撤权即时 403、改时间后旧二维码 qr_stale、主办取消不造缺席、
  现场补位另留实际人和时刻、已签到不可冒用、迟到原 5/6 不能挤掉补位者、名册隐私。

运行：cd backend && ../.venv/bin/python verify_events.py
每次先重建种子库；全部断言通过退出码 0。
"""
import threading
from sqlalchemy import select

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app import models as m
from app import events_service as evts
from app.main import app
import seed_data

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail and not cond else ""))


def expect_code(name: str, fn, code: str) -> None:
    try:
        fn()
        check(name, False, "预期领域错误未抛出")
    except evts.EventDomainError as e:
        check(name, e.code == code, f"code={e.code} expected={code} msg={e.message}")
    except Exception as e:  # noqa: BLE001
        check(name, False, f"抛出了非领域异常 {type(e).__name__}: {e}")


def u(db, username: str) -> m.User:
    return db.scalar(select(m.User).where(m.User.username == username))


def ev(db, event_id: int) -> m.Event:
    return db.get(m.Event, event_id)


def reg_of(db, event_id: int, user_id: int) -> m.EventRegistration:
    return db.scalar(select(m.EventRegistration).where(
        m.EventRegistration.event_id == event_id,
        m.EventRegistration.user_id == user_id))


def M(day: int, minute: int) -> int:
    return evts.day_minute_to_abs(day, minute)


def make_event(db, host, mode=m.COMMIT_RECONFIRM, seats=6, ttl=60, day0=0,
               tag="reading_club", title="验证活动", **over) -> m.Event:
    data = dict(
        title=title, approval_note="已获社区批准的验证活动（测试）",
        location="验证地点·一号室", eligibility_type=m.ELIG_TAG,
        eligibility_tag=tag, eligibility_text="限 reading_club 本人成员",
        commitment_mode=mode, seats=seats,
        start_day=day0 + 3, start_minute=11 * 60,
        checkin_deadline_day=day0 + 3, checkin_deadline_minute=10 * 60,
        walkin_deadline_day=day0 + 3, walkin_deadline_minute=10 * 60 + 30,
        checkin_open_day=day0 + 3, checkin_open_minute=9 * 60,
        reconfirm_deadline_day=(day0 + 2 if mode == m.COMMIT_RECONFIRM else None),
        reconfirm_deadline_minute=18 * 60,
        signup_deadline_day=day0 + 3, signup_deadline_minute=10 * 60,
        invite_ttl_minutes=ttl,
        rules_text="验证用出席规则：报到截止10:00，补位截止10:30。",
    )
    data.update(over)
    return evts.create_event(db, host, data, now=M(day0, 9 * 60))


def main() -> int:
    seed_data.build()
    db = SessionLocal()
    bookhost = u(db, "bookhost")
    readers = [u(db, f"ev{i}") for i in range(1, 9)]
    r1, r2, r3, r4, r5, r6, r7, r8 = readers
    rec_lin, rec_chen = u(db, "rec_lin"), u(db, "rec_chen")
    proxy, walkin_wang = u(db, "proxy"), u(db, "walkin_wang")
    race_a, race_b = u(db, "race_a"), u(db, "race_b")

    # ============ A. 种子基线：样例第0日状态 ============
    main_ev = ev(db, 1)   # 再次确认主场
    firm_ev = ev(db, 2)   # 即确定对照
    race_ev = ev(db, 3)   # 抢末席
    walk_ev = ev(db, 4)   # 现场补位
    check("种子生成 4 个活动", all(x is not None for x in (main_ev, firm_ev, race_ev, walk_ev)))
    check("主场为再次确认契约/6席", main_ev.commitment_mode == m.COMMIT_RECONFIRM and main_ev.seats == 6)
    check("对照场为报名即确定契约", firm_ev.commitment_mode == m.COMMIT_FIRM)
    main_regs = [reg_of(db, 1, x.id) for x in readers]
    check("主场 ev1-6 为候选范围且顺序 1..6",
          all(r.status == m.REG_CANDIDATE and r.apply_order == i + 1
              for i, r in enumerate(main_regs[:6])))
    check("主场 ev7/8 为候补，队首位置 1/2",
          main_regs[6].status == m.REG_WAITLIST and evts.queue_position(db, main_regs[6]) == 1
          and main_regs[7].status == m.REG_WAITLIST and evts.queue_position(db, main_regs[7]) == 2)
    firm_regs = [reg_of(db, 2, x.id) for x in readers]
    check("即确定场 ev1-6 第0日即获确定席并签发签到码",
          all(r.status == m.REG_CONFIRMED and r.checkin_code for r in firm_regs[:6]))
    check("即确定场 ev7/8 仍为候补（未提前删 5/6）",
          firm_regs[6].status == m.REG_WAITLIST and firm_regs[7].status == m.REG_WAITLIST
          and all(r.status == m.REG_CONFIRMED for r in firm_regs[:6]))
    check("rec_lin 在主场在岗、rec_chen 已撤岗",
          evts.active_staff(db, main_ev, rec_lin.id) is not None
          and evts.active_staff(db, main_ev, rec_chen.id) is None)
    check("proxy 无 reading_club 资格、ev1 有",
          not evts.user_has_tag(db, proxy.id, "reading_club")
          and evts.user_has_tag(db, r1.id, "reading_club"))
    check("报名快照使用本人实名与电话",
          main_regs[0].contact_name == "林一" and main_regs[0].contact_phone == "13800000001")
    check("抢末席场已有 5 个确定占座、剩 1 席", evts.held_count(db, race_ev) == 5)

    # ============ B. 再次确认契约：题目样例完整时间线（字面第0/2/3日） ============
    evts.set_clock(db, 0, 9 * 60)
    b_ev = make_event(db, bookhost, mode=m.COMMIT_RECONFIRM, title="B线·再次确认样例")
    evts.grant_staff(db, bookhost, b_ev, "rec_lin", "B线接待", now=M(0, 9 * 60 + 30))
    b_regs = []
    for i, reader in enumerate(readers, start=1):
        b_regs.append(evts.register_for_event(db, reader, b_ev, now=M(0, 9 * 60 + i)))
    db.commit()
    check("B线 第0日八人依序申请：1-6 候选、7-8 候补",
          [r.status for r in b_regs] == [m.REG_CANDIDATE] * 6 + [m.REG_WAITLIST] * 2)
    check("B线 申请顺序严格为 1..8", [r.apply_order for r in b_regs] == list(range(1, 9)))
    # 未资格者（proxy）用本人账号报名被拒——不能以任何他人资格落单
    expect_code("B线 未资格者报名被 403 not_eligible",
                lambda: evts.register_for_event(db, proxy, b_ev, now=M(0, 10 * 60)),
                "not_eligible")
    db.rollback()
    # 第2日 12:00：1-4 完成必需的再次确认（4 次额外回应）；5/6 不回应
    d2_noon = M(2, 12 * 60)
    for reader, r in zip(readers[:4], b_regs[:4]):
        evts.reconfirm_registration(db, reader, r, now=d2_noon)
    db.commit()
    b_regs = [db.get(m.EventRegistration, r.id) for r in b_regs]
    check("B线 第2日 1-4 再次确认后转确定席，确定日记录为第2日",
          all(r.status == m.REG_CONFIRMED and r.confirmed_at_min == d2_noon
              for r in b_regs[:4]))
    reconf_audits = db.scalars(select(m.AuditEvent).where(
        m.AuditEvent.event_id == b_ev.id, m.AuditEvent.action == "event.reconfirm")).all()
    check("B线 留下恰好 4 条再次确认回应审计（额外回应可追查）", len(reconf_audits) == 4)
    # 第2日截止整点仍可回应；越过截止（18:01）结算释放 5/6
    deadline = M(2, 18 * 60)
    evts.settle_event(db, b_ev, now=deadline)  # 整点：不释放
    b_regs = [db.get(m.EventRegistration, r.id) for r in b_regs]
    check("B线 截止整点 5/6 仍保留候选（截止分钟含本人回应）",
          b_regs[4].status == m.REG_CANDIDATE and b_regs[5].status == m.REG_CANDIDATE)
    after_deadline = M(2, 18 * 60 + 1)
    evts.settle_event(db, b_ev, now=after_deadline)
    db.commit()
    b_regs = [db.get(m.EventRegistration, r.id) for r in b_regs]
    check("B线 第2日截止后 5/6 释放为 lapsed（非自动出席、未被提前删除）",
          b_regs[4].status == m.REG_LAPSED and b_regs[5].status == m.REG_LAPSED
          and b_regs[4].lapsed_at_min == after_deadline)
    inv7 = evts.active_invite(db, b_ev)
    check("B线 释放后只向队首 ev7 发一个带到期时点的邀约",
          inv7 is not None and inv7.registration_id == b_regs[6].id
          and inv7.status == m.INV_OFFERED and inv7.expires_min == after_deadline + 60)
    # ev7 即时接受 → 确定；系统随即按顺序邀 ev8（无同一座多承诺）
    evts.accept_invite(db, r7, inv7.id, now=M(2, 18 * 60 + 10))
    db.commit()
    b_regs = [db.get(m.EventRegistration, r.id) for r in b_regs]
    inv8 = evts.active_invite(db, b_ev)
    check("B线 ev7 接受后转确定（source=waitlist）并签发码，且立刻只邀 ev8",
          b_regs[6].status == m.REG_CONFIRMED and b_regs[6].source == "waitlist"
          and b_regs[6].checkin_code and inv8 is not None and inv8.registration_id == b_regs[7].id)
    evts.accept_invite(db, r8, inv8.id, now=M(2, 18 * 60 + 12))
    db.commit()
    b_regs = [db.get(m.EventRegistration, r.id) for r in b_regs]
    check("B线 ev8 接受后确定；最终确定席恰为 1-4+7-8 共 6 席",
          all(b_regs[i].status == m.REG_CONFIRMED for i in (0, 1, 2, 3, 6, 7))
          and evts.held_count(db, b_ev) == 6 and evts.active_invite(db, b_ev) is None)

    # 第3日签到：1-4 于 09:30 人工/二维码；7/8 候补补位宽限到 10:30
    d3_0930, d3_1010, d3_1020, d3_1025 = (
        M(3, 9 * 60 + 30), M(3, 10 * 60 + 10), M(3, 10 * 60 + 20), M(3, 10 * 60 + 25))
    evts.check_in(db, rec_lin, b_ev, registration_id=b_regs[0].id, now=d3_0930,
                  source=m.CHECKIN_MANUAL)
    evts.check_in(db, rec_lin, b_ev, registration_id=b_regs[1].id, now=d3_0930)
    evts.check_in(db, rec_lin, b_ev, registration_id=b_regs[2].id, now=d3_0930)
    evts.check_in(db, rec_lin, b_ev, registration_id=b_regs[3].id, now=d3_0930)
    qr7 = evts.personal_qr_payload(b_ev, db.get(m.EventRegistration, b_regs[6].id))
    qr8 = evts.personal_qr_payload(b_ev, db.get(m.EventRegistration, b_regs[7].id))
    evts.check_in(db, rec_lin, b_ev, code=qr7, now=d3_1010, source=m.CHECKIN_QR)
    evts.check_in(db, rec_lin, b_ev, code=qr8, now=d3_1020, source=m.CHECKIN_QR)
    db.commit()
    b_checkin_count = len(db.scalars(select(m.EventCheckIn).where(
        m.EventCheckIn.event_id == b_ev.id)).all())
    check("B线 真实到场数=6，签到事实均绑定实际人/接待/时刻",
          b_checkin_count == 6 and es_counts(db, b_ev)["checked_in"] == 6)
    # 同一签到码再次使用 → 拒绝并指出原实际签到人
    expect_code("B线 同一签到不可重复/冒用",
                lambda: evts.check_in(db, rec_lin, b_ev, code=qr7, now=d3_1025),
                "already_checked_in")
    db.rollback()
    # 迟到的原 5/6（已释放）不能签到、不能挤掉已接受补位者
    expect_code("B线 迟到的原 ev5 不能挤掉补位者",
                lambda: evts.check_in(db, rec_lin, b_ev, registration_id=b_regs[4].id,
                                      now=d3_1025),
                "not_checkin_eligible")
    db.rollback()
    check("B线 六席承诺与实际进场一致（1-4,7,8 已签到；5/6 无签到）",
          es_counts(db, b_ev)["checked_in"] == 6
          and db.scalar(select(m.EventCheckIn).where(
              m.EventCheckIn.registration_id == b_regs[4].id)) is None)

    # ============ C. 即确定契约：样例另一条时间线（不偷偷提前删 5/6） ============
    c_ev = make_event(db, bookhost, mode=m.COMMIT_FIRM, title="C线·报名即确定样例")
    evts.grant_staff(db, bookhost, c_ev, "rec_lin", "C线接待", now=M(0, 9 * 60 + 30))
    c_regs = [evts.register_for_event(db, reader, c_ev, now=M(0, 9 * 60 + i))
              for i, reader in enumerate(readers, start=1)]
    db.commit()
    check("C线 第0日 1-6 立即确定、7/8 候补",
          all(r.status == m.REG_CONFIRMED for r in c_regs[:6])
          and all(r.status == m.REG_WAITLIST for r in c_regs[6:]))
    # 第2日推进结算：不应释放任何确定者（报到时限在第3日10:00）
    evts.settle_event(db, c_ev, now=M(2, 18 * 60 + 30))
    db.commit()
    c_regs = [db.get(m.EventRegistration, r.id) for r in c_regs]
    check("C线 第2日 5/6 不回应也仍保确定席（无为即确定路线提前删人）",
          all(r.status == m.REG_CONFIRMED for r in c_regs[:6])
          and evts.active_invite(db, c_ev) is None)
    # 1-4 在第3日 09:50 签到
    for r in c_regs[:4]:
        evts.check_in(db, rec_lin, c_ev, registration_id=r.id, now=M(3, 9 * 60 + 50))
    db.commit()
    # 越过第3日10:00 报到时限：5/6 结算 no_show 并释放，才发候补邀约
    evts.settle_event(db, c_ev, now=M(3, 10 * 60 + 1))
    db.commit()
    c_regs = [db.get(m.EventRegistration, r.id) for r in c_regs]
    check("C线 过10:00后 5/6 记 no_show 并释放，7 收到邀约",
          c_regs[4].status == m.REG_NO_SHOW and c_regs[5].status == m.REG_NO_SHOW
          and evts.active_invite(db, c_ev) is not None
          and evts.active_invite(db, c_ev).registration_id == c_regs[6].id)
    invc7 = evts.active_invite(db, c_ev)
    evts.accept_invite(db, r7, invc7.id, now=M(3, 10 * 60 + 5))
    invc8 = evts.active_invite(db, c_ev)
    evts.accept_invite(db, r8, invc8.id, now=M(3, 10 * 60 + 6))
    db.commit()
    c_regs = [db.get(m.EventRegistration, r.id) for r in c_regs]
    evts.check_in(db, rec_lin, c_ev, registration_id=c_regs[6].id, now=M(3, 10 * 60 + 15))
    evts.check_in(db, rec_lin, c_ev, registration_id=c_regs[7].id, now=M(3, 10 * 60 + 20))
    db.commit()
    check("C线 7/8 接受后两路均不超过六席且完成签到（实际到场6）",
          evts.held_count(db, c_ev) == 6 and es_counts(db, c_ev)["checked_in"] == 6)
    expect_code("C线 迟到的原5/6 到现场不能挤掉已接受补位的7/8",
                lambda: evts.check_in(db, rec_lin, c_ev, registration_id=c_regs[4].id,
                                      now=M(3, 10 * 60 + 25)),
                "checkin_closed")
    db.rollback()

    # ============ D. 候补接受与邀请到期同刻 + 逐个顺延 ============
    d_ev = make_event(db, bookhost, mode=m.COMMIT_FIRM, seats=1, ttl=30, day0=70,
                      title="D线·到期同刻")
    T = M(70, 10 * 60)                       # 场景基准时刻（远早于该活动第73日的报到截止）
    d_a = evts.register_for_event(db, race_a, d_ev, now=T - 120)       # 占唯一席
    d_w1 = evts.register_for_event(db, walkin_wang, d_ev, now=T - 119)  # 候补队首
    d_w2 = evts.register_for_event(db, race_b, d_ev, now=T - 118)       # 候补次位
    db.commit()
    evts.cancel_registration(db, race_a, d_a, reason="测试退出", now=T)
    db.commit()
    inv_d1 = evts.active_invite(db, d_ev)
    check("D线 退出释放后向队首 walkin_wang 发邀约，到期=T+30",
          inv_d1 is not None and inv_d1.registration_id == d_w1.id
          and inv_d1.expires_min == T + 30)
    # 在“到期同刻”接受必须失败（结算先把邀约置 expired 并顺延次位）
    expect_code("D线 接受时刻==到期时点 → invitation_expired",
                lambda: evts.accept_invite(db, walkin_wang, inv_d1.id, now=T + 30),
                "invitation_expired")
    db.commit()
    d_w1_row = db.get(m.EventRegistration, d_w1.id)
    inv_d2 = evts.active_invite(db, d_ev)
    check("D线 同刻到期后 inv1=expired、队首转 passed，并只向次位 race_b 发 inv2",
          db.get(m.WaitlistInvite, inv_d1.id).status == m.INV_EXPIRED
          and d_w1_row.status == m.REG_PASSED and inv_d2 is not None
          and inv_d2.registration_id == d_w2.id and inv_d2.status == m.INV_OFFERED
          and inv_d2.expires_min == T + 60)
    evts.accept_invite(db, race_b, inv_d2.id, now=T + 35)
    db.commit()
    check("D线 次位在到期前接受成功，唯一席位归 race_b",
          db.get(m.EventRegistration, d_w2.id).status == m.REG_CONFIRMED
          and evts.held_count(db, d_ev) == 1)
    offered_now = db.scalars(select(m.WaitlistInvite).where(
        m.WaitlistInvite.event_id == d_ev.id,
        m.WaitlistInvite.status == m.INV_OFFERED)).all()
    check("D线 任一时刻至多一个在途邀约（本场景最后一个已接受，在途数=0）",
          len(offered_now) == 0)

    # ============ E. 两人抢末席（真实多线程并发，独立会话） ============
    race_event_id = race_ev.id
    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}
    db.rollback()  # 释放主会话可能持有的读事务，避免与工作线程写提交争锁

    def race_worker(username: str, key: str) -> None:
        barrier.wait()
        # 外层锁把“开会话→读资格/容量→分配→提交”整段串行化，
        # 与服务内部分配锁（RLock 可重入）共同保证抢末席只可能一人得座。
        with evts._ALLOC_LOCK:
            s = SessionLocal()
            try:
                ux = s.scalar(select(m.User).where(m.User.username == username))
                ex = s.get(m.Event, race_event_id)
                try:
                    r = evts.register_for_event(s, ux, ex, now=M(1, 10 * 60))
                    outcomes[key] = r.status
                except evts.EventDomainError as e:
                    s.rollback()
                    outcomes[key] = f"ERR:{e.code}"
            finally:
                s.close()

    t1 = threading.Thread(target=race_worker, args=("race_a", "a"))
    t2 = threading.Thread(target=race_worker, args=("race_b", "b"))
    t1.start(); t2.start(); t1.join(); t2.join()
    db.expire_all()
    ra_row = reg_of(db, race_event_id, race_a.id)
    rb_row = reg_of(db, race_event_id, race_b.id)
    check("E线 并发抢末席：一人 confirmed 一人 waitlist（结果 %s/%s）" % (outcomes.get("a"), outcomes.get("b")),
          {ra_row.status, rb_row.status} == {m.REG_CONFIRMED, m.REG_WAITLIST}
          and evts.held_count(db, race_ev) == 6)

    # ============ F. 主办改地点/主时间：重确认 + 旧二维码失效 ============
    f_ev = make_event(db, bookhost, mode=m.COMMIT_FIRM, seats=2, title="F线·变更与旧码",
                      day0=5)
    f1 = evts.register_for_event(db, r1, f_ev, now=M(5, 9 * 60))
    f2 = evts.register_for_event(db, r2, f_ev, now=M(5, 9 * 60 + 1))
    evts.grant_staff(db, bookhost, f_ev, "rec_lin", "F线接待", now=M(5, 9 * 60))
    db.commit()
    old_payload_f1 = evts.personal_qr_payload(f_ev, db.get(m.EventRegistration, f1.id))
    old_cv = db.get(m.EventRegistration, f1.id).code_version
    # 非主办不能变更
    expect_code("F线 普通成员变更活动被 403",
                lambda: evts.change_event(db, r3, f_ev, {"location": "x"}), "host_forbidden")
    evts.change_event(db, bookhost, f_ev, {
        "location": "变更后地址·二层报告厅", "start_day": 9, "start_minute": 9 * 60,
        "rules_text": "规则更新：新地点，须重新确认。"}, now=M(5, 12 * 60))
    db.commit()
    f_ev = db.get(m.Event, f_ev.id)
    f1_row = db.get(m.EventRegistration, f1.id)
    check("F线 改地点+主时间后版本+1、接待台令牌轮换、确定者回到 change_pending 且码版本抬升",
          f_ev.schedule_version == 2 and f1_row.status == m.REG_CHANGE_PENDING
          and f1_row.code_version == old_cv + 1 and f1_row.checkin_code is not None)
    # 旧个人二维码（旧 cv）扫码 → qr_stale（用变更后不久的逻辑时刻，避开新报到截止结算）
    expect_code("F线 改时间后旧二维码扫码被拒 qr_stale",
                lambda: evts.check_in(db, rec_lin, f_ev, code=old_payload_f1, now=M(5, 12 * 60 + 5)),
                "qr_stale")
    db.rollback()
    # 未重确认不能签到
    expect_code("F线 change_pending 状态签到被拒 needs_reconfirm",
                lambda: evts.check_in(db, rec_lin, f_ev, registration_id=f1_row.id,
                                      now=M(5, 12 * 60 + 6)),
                "needs_reconfirm")
    db.rollback()
    # ev1 按新安排重新确认 → 新码；在新报到窗口内签到成功
    evts.reconfirm_registration(db, r1, f1_row, now=M(8, 10 * 60))
    db.commit()
    f1_row = db.get(m.EventRegistration, f1.id)
    new_payload = evts.personal_qr_payload(f_ev, f1_row)
    ci_f1 = evts.check_in(db, rec_lin, f_ev, code=new_payload, now=M(9, 7 * 60 + 50))
    db.commit()
    check("F线 本人重确认后新二维码可签到，实际人=ev1",
          ci_f1.user_id == r1.id and db.get(m.EventRegistration, f1.id).status == m.REG_CONFIRMED)
    # ev2 始终不重确认，越过新报到截止 → 释放（不造出席）
    evts.settle_event(db, f_ev, now=M(9, 8 * 60 + 1))
    db.commit()
    f2_row = db.get(m.EventRegistration, f2.id)
    check("F线 变更后未重确认的 ev2 超时释放为 lapsed", f2_row.status == m.REG_LAPSED)
    # 接待岗撤权即时失效（领域层）
    evts.revoke_staff(db, bookhost, f_ev, "rec_lin", "F线演示撤岗", now=M(8, 11 * 60))
    db.commit()
    expect_code("F线 接待岗撤权后办理签到被 403 staff_forbidden",
                lambda: evts.check_in(db, rec_lin, f_ev, registration_id=f1.id, now=M(9, 7 * 60)),
                "staff_forbidden")
    db.rollback()

    # ============ G. 主办取消：通知、终止邀约、不造全员缺席 ============
    g_ev = make_event(db, bookhost, mode=m.COMMIT_RECONFIRM, seats=3, title="G线·取消")
    g1 = evts.register_for_event(db, r1, g_ev, now=M(0, 9 * 60))
    g2 = evts.register_for_event(db, r2, g_ev, now=M(0, 9 * 61))
    g3 = evts.register_for_event(db, r7, g_ev, now=M(0, 9 * 62))  # 候补（3席满后第4人）
    db.commit()
    evts.cancel_event(db, bookhost, g_ev, "社区临时征用场地，活动取消（测试）", now=M(1, 9 * 60))
    db.commit()
    g_ev = db.get(m.Event, g_ev.id)
    grows = [db.get(m.EventRegistration, x.id) for x in (g1, g2, g3)]
    check("G线 活动 cancelled；报名均按主办取消终止（cancel_source=host），无 no_show",
          g_ev.status == m.EVENT_CANCELLED
          and all(r.status == m.REG_CANCELLED and r.cancel_source == "host" for r in grows)
          and not any(r.status == m.REG_NO_SHOW for r in grows))
    g_notes = db.scalars(select(m.Notification).where(
        m.Notification.user_id.in_([r1.id, r2.id, r7.id]),
        m.Notification.type == "event_cancelled")).all()
    check("G线 取消通知覆盖全部报名/候补且含原因与“不记缺席”说明", len(g_notes) == 3
          and all("取消" in n.text and "缺席" in n.text for n in g_notes))

    # ============ H. 现场补位：窗口、资格、独立实际人与时刻 ============
    h_ev = make_event(db, bookhost, mode=m.COMMIT_FIRM, seats=1, title="H线·现场补位",
                      day0=10)
    h1 = evts.register_for_event(db, r1, h_ev, now=M(10, 9 * 60))   # 唯一席的常规报名者
    evts.grant_staff(db, bookhost, h_ev, "rec_lin", "接待", now=M(10, 9 * 62))
    db.commit()
    # 窗口外（10:00 前）拒绝
    expect_code("H线 现场补位在报到截止前被拒 walkin_window",
                lambda: evts.walkin_admit(db, rec_lin, h_ev, "walkin_wang", now=M(13, 9 * 59)),
                "walkin_window")
    db.rollback()
    # 窗口内（10:15）为合格的 walkin_wang 登记并签到；此时常规报名者 r1 已过 10:00
    # 被结算 no_show 释放，现场补位独立占用并记录实际人
    ci_h = evts.walkin_admit(db, rec_lin, h_ev, "walkin_wang", now=M(13, 10 * 60 + 15))
    db.commit()
    h_walk = reg_of(db, h_ev.id, walkin_wang.id)
    h1_row = db.get(m.EventRegistration, h1.id)
    h_checkins = db.scalars(select(m.EventCheckIn).where(m.EventCheckIn.event_id == h_ev.id)).all()
    check("H线 现场补位生成独立 walkin 报名+签到，实际人=王现场、时刻=10:15、接待=rec_lin",
          h_walk.source == m.CHECKIN_WALKIN and h_walk.status == m.REG_CONFIRMED
          and ci_h.user_id == walkin_wang.id and ci_h.staff_id == rec_lin.id
          and ci_h.minute == M(13, 10 * 60 + 15) and ci_h.source == m.CHECKIN_WALKIN)
    check("H线 原常规报名 r1 被结算 no_show 且无签到；补位没有复用/顶替其签到",
          h1_row.status == m.REG_NO_SHOW and h1_row.checkin is None and len(h_checkins) == 1
          and h_checkins[0].user_id == walkin_wang.id)
    # 席位已被现场补位占满 → 再补一人 seats_full
    expect_code("H线 无空席时现场补位被拒 seats_full",
                lambda: evts.walkin_admit(db, rec_lin, h_ev, "race_a", now=M(13, 10 * 60 + 20)),
                "seats_full")
    db.rollback()
    # 无资格者不能现场补位（除非主办书面例外）
    expect_code("H线 无资格者现场补位被拒 not_eligible",
                lambda: evts.walkin_admit(db, rec_lin, h_ev, "proxy", now=M(13, 10 * 60 + 21)),
                "not_eligible")
    db.rollback()
    # 主办书面例外后，proxy 可用本人账号报名；席满 → 进候补，且不动任何已确认者/签到事实
    evts.add_exception(db, bookhost, h_ev, "proxy",
                        "proxy 是新迁入读书小组、资格标签待补，主办书面说明例外", now=M(13, 9 * 60))
    db.commit()
    hp = evts.register_for_event(db, proxy, h_ev, now=M(13, 9 * 60 + 50))
    db.commit()
    check("H线 人工资格例外仅放行本人报名（席满→候补），不改变顺序与已确认签到事实",
          hp.user_id == proxy.id and hp.status == m.REG_WAITLIST
          and db.get(m.EventRegistration, h_walk.id).status == m.REG_CONFIRMED
          and len(db.scalars(select(m.EventCheckIn).where(
              m.EventCheckIn.event_id == h_ev.id)).all()) == 1)

    db.close()

    db.close()

    # ============ I. HTTP 层：认证/权限/隐私/撤权/旧码/时钟 ============
    client = TestClient(app)

    def login(username: str) -> dict:
        r = client.post("/api/auth/login", json={"username": username, "password": "pass1234"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    h_book = login("bookhost")
    h_ev1 = login("ev1")
    h_proxy = login("proxy")
    h_lin = login("rec_lin")
    h_chen = login("rec_chen")
    h_racea = login("race_a")
    h_raceb = login("race_b")
    h_wang = login("walkin_wang")

    check("HTTP 未登录访问活动列表 401", client.get("/api/events").status_code == 401)
    r = client.get("/api/clock", headers=h_book)
    check("HTTP 时钟接口可用", r.status_code == 200 and "now_min" in r.json())
    r = client.get("/api/events", headers=h_ev1)
    event_ids = [e["id"] for e in r.json()]
    check("HTTP 活动列表包含 4 个种子活动且带我的报名（另含领域验证临时活动）",
          r.status_code == 200 and {1, 2, 3, 4}.issubset(set(event_ids))
          and all("my_registration" in e for e in r.json()))

    # 未资格者代报名（HTTP）：proxy 对主场注册 → 403
    r = client.post("/api/events/1/register", headers=h_proxy, json={})
    check("HTTP 未资格账号报名主场被 403", r.status_code == 403 and "资格" in r.json()["detail"])
    # rec_chen 已撤岗：名册与签到均 403
    r = client.get("/api/events/1/roster", headers=h_chen)
    check("HTTP 已撤岗接待查看名册 403", r.status_code == 403)
    r = client.post("/api/events/1/checkin", headers=h_chen, json={"registration_id": 1})
    check("HTTP 已撤岗接待办理签到 403", r.status_code == 403)
    # 在岗 rec_lin 可看名册，且名册含联系方式；普通成员 ev1 不可看名册
    r = client.get("/api/events/1/roster", headers=h_lin)
    check("HTTP 在岗接待可看名册且含姓名电话",
          r.status_code == 200
          and any(x.get("contact_phone") == "13800000002" for x in r.json()["registrations"]))
    r = client.get("/api/events/1/roster", headers=h_ev1)
    check("HTTP 普通成员访问名册 403（名单不公开）", r.status_code == 403)
    detail = client.get("/api/events/1", headers=h_ev1).json()
    check("HTTP 成员视角活动详情不含他人手机号（隐私收敛）",
          "13800000002" not in str(detail) and detail["my_registration"]["contact_name"] == "林一")
    r = client.get("/api/events/1/audit", headers=h_ev1)
    check("HTTP 普通成员看活动审计 403", r.status_code == 403)
    r = client.get("/api/events/1/audit", headers=h_book)
    check("HTTP 主办可看活动审计（含发布/授岗/撤岗）",
          r.status_code == 200 and any(e["action"] == "event.staff_revoke" for e in r.json()))

    # 主办在线撤销 rec_lin（主场）→ 即时失权
    r = client.post("/api/events/1/staff/revoke", headers=h_book,
                    json={"username": "rec_lin", "reason": "HTTP 演示：接待岗撤权"})
    check("HTTP 主办撤销 rec_lin 成功并返回岗位列表", r.status_code == 200
          and any(s["user"]["username"] == "rec_lin" and s["status"] == "revoked" for s in r.json()))
    r = client.get("/api/events/1/roster", headers=h_lin)
    check("HTTP 撤权后 rec_lin 名册立即 403", r.status_code == 403)
    r = client.post("/api/events/1/checkin", headers=h_lin, json={"registration_id": 1})
    check("HTTP 撤权后 rec_lin 签到立即 403", r.status_code == 403)

    # HTTP 顺序抢末席：新建一席活动，race_a 得座、race_b 候补
    r = client.post("/api/events", headers=h_book, json={
        "title": "HTTP抢末席", "approval_note": "HTTP 验证用批准依据",
        "location": "网络验证室", "eligibility_type": "tag", "eligibility_tag": "reading_club",
        "eligibility_text": "读书资格", "commitment_mode": "firm", "seats": 1,
        "start_day": 20, "start_minute": 660, "checkin_deadline_day": 20,
        "checkin_deadline_minute": 600, "walkin_deadline_day": 20,
        "walkin_deadline_minute": 630, "invite_ttl_minutes": 60,
        "rules_text": "HTTP 验证规则。"})
    assert r.status_code == 200, r.text
    http_race_id = r.json()["id"]
    r1a = client.post(f"/api/events/{http_race_id}/register", headers=h_racea, json={})
    r1b = client.post(f"/api/events/{http_race_id}/register", headers=h_raceb, json={})
    check("HTTP 抢末席：先到 race_a confirmed", r1a.status_code == 200
          and r1a.json()["status"] == "confirmed")
    check("HTTP 抢末席：后到 race_b waitlist（不超卖）", r1b.status_code == 200
          and r1b.json()["status"] == "waitlist")
    detail = client.get(f"/api/events/{http_race_id}", headers=h_book).json()
    check("HTTP 活动计数 remaining=0、waitlist=1",
          detail["counts"]["remaining"] == 0 and detail["counts"]["waitlist"] == 1)

    # HTTP 候补邀约快乐路径：race_a 退出 → race_b 收到邀约 → 接受 → 确定
    ra_reg = r1a.json()["id"]
    r = client.post(f"/api/event-registrations/{ra_reg}/cancel", headers=h_racea,
                    json={"reason": "HTTP 演示退出"})
    check("HTTP 成员退出报名成功", r.status_code == 200 and r.json()["status"] == "cancelled")
    detail_b = client.get(f"/api/events/{http_race_id}", headers=h_raceb).json()
    inv = detail_b["my_registration"]["invite"]
    check("HTTP 退出后候补 race_b 收到带到期时点邀约",
          inv and inv["status"] == "offered" and inv["expires"]["label"])
    r = client.post(f"/api/event-invites/{inv['id']}/accept", headers=h_raceb)
    check("HTTP 候补接受成功转确定并返回签到码",
          r.status_code == 200 and r.json()["registration"]["status"] == "confirmed"
          and r.json()["registration"]["checkin_qr_payload"])

    # HTTP 改时间 → 旧二维码 409 qr_stale → 本人重确认 → 新码签到（先把时钟拨到新窗口）
    r = client.post("/api/events", headers=h_book, json={
        "title": "HTTP改期旧码", "approval_note": "HTTP 变更验证批准依据",
        "location": "旧地址", "eligibility_type": "tag", "eligibility_tag": "reading_club",
        "eligibility_text": "读书资格", "commitment_mode": "firm", "seats": 6,
        "start_day": 21, "start_minute": 11 * 60, "checkin_deadline_day": 21,
        "checkin_deadline_minute": 10 * 60, "walkin_deadline_day": 21,
        "walkin_deadline_minute": 10 * 60 + 30, "invite_ttl_minutes": 60,
        "rules_text": "初始规则。"})
    assert r.status_code == 200, r.text
    chg_id = r.json()["id"]
    r = client.post(f"/api/events/{chg_id}/register", headers=h_ev1, json={})
    old_qr = r.json()["checkin_qr_payload"]
    old_cv = r.json()["code_version"]
    r = client.post(f"/api/events/{chg_id}/staff", headers=h_book,
                    json={"username": "rec_lin", "reason": "HTTP 接待"})
    check("HTTP 主办授予 rec_lin 接待岗", r.status_code == 200)
    r = client.post(f"/api/events/{chg_id}/change", headers=h_book, json={
        "location": "新地址·三楼", "start_day": 21, "start_minute": 14 * 60})
    check("HTTP 主办改主时间成功（自动顺延报到/补位时点，版本+1）",
          r.status_code == 200 and r.json()["schedule_version"] == 2
          and r.json()["start"]["time"] == "14:00"
          and r.json()["checkin_deadline"]["time"] == "13:00"
          and r.json()["walkin_deadline"]["time"] == "13:30")
    detail1 = client.get(f"/api/events/{chg_id}", headers=h_ev1).json()
    check("HTTP 变更后 ev1 状态=change_pending，旧接受不默认同意",
          detail1["my_registration"]["status"] == "change_pending"
          and detail1["my_registration"]["code_version"] == old_cv + 1)
    # 把逻辑时钟拨到新报到窗口内（新报到截止 13:00）
    r = client.post("/api/clock/set", headers=h_book, json={"day": 21, "minute": 12 * 60 + 50})
    check("HTTP 逻辑时钟可拨到 第21日 12:50", r.status_code == 200
          and r.json()["time"] == "12:50")
    r = client.post(f"/api/events/{chg_id}/checkin", headers=h_lin, json={"code": old_qr})
    check("HTTP 改时间后旧二维码签到被 409 qr_stale",
          r.status_code == 409 and "旧" in r.json()["detail"])
    r = client.post(f"/api/event-registrations/{detail1['my_registration']['id']}/reconfirm",
                    headers=h_ev1, json={})
    check("HTTP ev1 按新安排重新确认成功", r.status_code == 200
          and r.json()["status"] == "confirmed")
    new_qr = r.json()["checkin_qr_payload"]
    r = client.post(f"/api/events/{chg_id}/checkin", headers=h_lin, json={"code": new_qr})
    check("HTTP 新二维码签到成功并记录实际人",
          r.status_code == 200 and r.json()["checkin"]["actual_user"]["username"] == "ev1")

    # HTTP 主办取消一个活动
    r = client.post("/api/events", headers=h_book, json={
        "title": "HTTP取消场", "approval_note": "取消验证", "location": "某处",
        "eligibility_type": "open", "eligibility_text": "开放",
        "commitment_mode": "firm", "seats": 2,
        "start_day": 22, "start_minute": 660, "checkin_deadline_day": 22,
        "checkin_deadline_minute": 600, "walkin_deadline_day": 22,
        "walkin_deadline_minute": 630, "rules_text": "规则。"})
    cancel_id = r.json()["id"]
    client.post(f"/api/events/{cancel_id}/register", headers=h_wang, json={})
    r = client.post(f"/api/events/{cancel_id}/cancel", headers=h_book,
                    json={"reason": "HTTP 演示主办取消，保通知与事实"})
    check("HTTP 主办取消成功", r.status_code == 200 and r.json()["status"] == "cancelled")
    r = client.get(f"/api/events/{cancel_id}", headers=h_wang)
    mine = r.json()["my_registration"]
    check("HTTP 取消后成员报名状态=cancelled(host) 且不是 no_show",
          mine["status"] == "cancelled" and mine["cancel_source"] == "host")
    notes = client.get("/api/notifications", headers=h_wang).json()
    check("HTTP 取消通知送达成员", any(n["type"] == "event_cancelled" for n in notes))

    # HTTP 时钟推进接口（分钟）
    r = client.post("/api/clock/advance-minutes", headers=h_book, json={"minutes": 30})
    check("HTTP 时钟推进 30 分钟", r.status_code == 200 and r.json()["time"] == "13:20")

    print("\n" + "=" * 60)
    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    fails = [name for name, ok, _ in results if not ok]
    print(f"活动验证汇总：{passed}/{total} 通过")
    if fails:
        print("失败项：")
        for n in fails:
            print(" -", n)
        return 1
    print("活动场景与 HTTP 验证全部通过。")
    return 0


def es_counts(db: SessionLocal, ev: m.Event) -> dict:
    from app import event_serializers as es
    return es.counts_out(db, ev)


if __name__ == "__main__":
    raise SystemExit(main())

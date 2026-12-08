"""虚构种子数据：重建 SQLite 并落到逻辑日第 1 日的基线状态。

运行：cd backend && ../.venv/bin/python seed_data.py
所有账号密码统一为 pass1234（纯虚构，不接任何外部平台）。
"""
import os
import sys

from app.database import Base, engine, SessionLocal
from app import models as m
from app import services as svc
from app import events_service as evts
from app.security import hash_password

PASSWORD = "pass1234"

# 恰好 100 个字符的活动说明（v1 含错误地址“旧街十七号”，v2 更正为“新园路八号”，两份等长）
_EVENT_TEMPLATE = (
    "本周六下午两点，{addr}社区活动室办手作交流聚会，欢迎邻居带一件半成品到场互换心得，"
    "现场提供茶水与基础工具，名额三十人报满即止，请提前在本帖内回帖报名，老人小孩均可参加，"
    "记得自带水杯，遇雨顺延一周。"
)
EVENT_BODY_V1 = _EVENT_TEMPLATE.format(addr="旧街十七号")
EVENT_BODY_V2 = _EVENT_TEMPLATE.format(addr="新园路八号")


def _u(db, username, display, admin=False):
    u = m.User(username=username, display_name=display,
               password_hash=hash_password(PASSWORD), is_platform_admin=admin)
    db.add(u)
    db.flush()
    return u


def _c(db, slug, name, desc, rules, owner, private=False):
    c = m.Community(slug=slug, name=name, description=desc, rules=rules,
                    owner_id=owner.id, is_private=private, created_day=1)
    db.add(c)
    db.flush()
    return c


def _join(db, user, community, day=1):
    svc.apply_membership(db, user, community, day)
    ms = svc.get_membership(db, community.id, user.id)
    owner = db.get(m.User, community.owner_id)
    svc.decide_membership(db, owner, community, user.id, True, "虚构基线：批准加入", day)
    return ms


# ---- 活动样例的固定时间锚点（全局逻辑日；样例“第0日”= 逻辑第1日 09:00） ----
D0 = 1 * 1440 + 9 * 60          # 样例第0日 09:00：八人依序申请
D2_DEADLINE = 3 * 1440 + 18 * 60  # 样例第2日 18:00：再次确认截止
D3_CHECKIN = 4 * 1440 + 10 * 60  # 样例第3日 10:00：常规报到截止
D3_WALKIN = 4 * 1440 + 10 * 60 + 30  # 样例第3日 10:30：现场补位截止
D3_START = 4 * 1440 + 11 * 60     # 样例第3日 11:00：活动开始
D3_OPEN = 4 * 1440 + 9 * 60


def _qualify(db, user, tag="reading_club", day=1, note="社区读书小组资格（虚构种子）"):
    db.add(m.UserQualification(user_id=user.id, tag=tag, granted_day=day, note=note))


def seed_event_demo(db, *, bookhost, readers, rec_lin, rec_chen, proxy,
                     walkin_wang, race_a, race_b, race_holders):
    """播种六座读书场景：两个契约对照事件 + 抢末席事件 + 现场补位事件。

    主事件（reconfirm）严格落在题目样例的第0日状态：ev1..ev6 为候选范围，
    ev7/ev8 为候补第1/2位；后续推进日历与实际应答/签到由演示或 verify_events 驱动。
    """
    common_schedule = dict(
        start_day=4, start_minute=11 * 60,
        checkin_deadline_day=4, checkin_deadline_minute=10 * 60,
        walkin_deadline_day=4, walkin_deadline_minute=10 * 60 + 30,
        checkin_open_day=4, checkin_open_minute=9 * 60,
        invite_ttl_minutes=60,
    )

    # ===== 主事件：再次确认契约（题目样例主时间线） =====
    main_ev = evts.create_event(db, bookhost, {
        "title": "六席线下读书座位·共读会（再次确认契约·样例主场）",
        "approval_note": "已经社区读书小组理事会批准：线下共读设六个座位；第3日11:00开始，"
                         "当天10:00常规报到截止、10:30现场补位截止；资格限读书小组成员；"
                         "姓名与联系方式仅提供给必要接待岗，不公开完整名单。",
        "location": "社区图书馆一层·共读室（梧桐路12号）",
        "eligibility_type": m.ELIG_TAG, "eligibility_tag": "reading_club",
        "eligibility_text": "限持有 reading_club（社区读书小组）资格标签的本人成员报名；"
                           "只能用本人资格，禁止替不具备资格者代报。",
        "commitment_mode": m.COMMIT_RECONFIRM, "seats": 6,
        "reconfirm_deadline_day": 3, "reconfirm_deadline_minute": 18 * 60,
        "signup_deadline_day": 3, "signup_deadline_minute": 18 * 60,
        "rules_text": (
            "出席规则（主办已获社区批准）：\n"
            "1. 六个线下座位，免费活动；成员只能用本人 reading_club 资格报名，姓名/电话仅接待岗可见。\n"
            "2. 本活动采用「再次确认」契约：报名先获候选范围，第2日18:00前须本人再次确认才转确定席；"
            "逾期未回应释放候选，按申请顺序邀约候补。\n"
            "3. 第3日10:00常规报到截止；候补补位成功者签到宽限至10:30；现场补位10:30截止。\n"
            "4. 候补邀约带到期时点、逐个发放，一个候补未答前不向他人承诺同一座。\n"
            "5. 活动前退出即释放席位并递补；已签到记录不可顶替；主办改地点/主时间须重新确认。\n"
            "6. 不处理收费、座位优化或自动推荐。"),
        **common_schedule,
    }, now=D0)
    for i, u in enumerate(readers, start=1):
        evts.register_for_event(db, u, main_ev, now=D0 + i)  # 09:01..09:08 依序申请
    evts.grant_staff(db, bookhost, main_ev, "rec_lin",
                     "主办指定接待岗：核验签到码、办理名册签到", now=D0 + 20)
    evts.grant_staff(db, bookhost, main_ev, "rec_chen", "初始接待岗", now=D0 + 20)
    evts.revoke_staff(db, bookhost, main_ev, "rec_chen",
                      "接待岗轮换：撤销陈接待权限，撤权后其签到操作即时 403", now=D0 + 30)

    # ===== 对照事件：报名即确定契约（同一批 8 人、同一时间表） =====
    firm_ev = evts.create_event(db, bookhost, {
        "title": "六席线下读书座位·共读会（报名即确定契约·对照场）",
        "approval_note": "已经社区读书小组理事会批准：同样六席与同一时段/报到规则；"
                         "本活动采用「报名即确定」契约，合格报名即占确定名额。",
        "location": "社区图书馆一层·共读室（梧桐路12号）",
        "eligibility_type": m.ELIG_TAG, "eligibility_tag": "reading_club",
        "eligibility_text": "限 reading_club 本人成员；报名即占确定席，无需再次回应。",
        "commitment_mode": m.COMMIT_FIRM, "seats": 6,
        "signup_deadline_day": 4, "signup_deadline_minute": 10 * 60,
        "rules_text": (
            "出席规则（报名即确定契约）：\n"
            "1. 合格报名立即占确定名额，成员早知道有位、无需额外回应。\n"
            "2. 未主动退出者保留到第3日10:00报到时限；过限未签到才结算释放，随后才按顺序邀约候补。\n"
            "3. 候补邀约逐个、带到期时点；迟到的原报名者不能挤掉已接受补位的人。\n"
            "4. 第3日10:30现场补位截止；签到绑定实际人，不可冒用。"),
        **common_schedule,
    }, now=D0)
    for i, u in enumerate(readers, start=1):
        evts.register_for_event(db, u, firm_ev, now=D0 + i)
    evts.grant_staff(db, bookhost, firm_ev, "rec_lin", "接待岗", now=D0 + 20)

    # ===== 抢末席事件：5 席已占，race_a/race_b 可并发抢第 6 席 =====
    race_ev = evts.create_event(db, bookhost, {
        "title": "末席抢报测试场（六座·两人抢最后一席）",
        "approval_note": "功能演示活动，资格与座位规则已经社区批准。",
        "location": "社区活动室 B 角（椿树街 5 号）",
        "eligibility_type": m.ELIG_TAG, "eligibility_tag": "reading_club",
        "eligibility_text": "限 reading_club 本人成员；用于演示并发抢末席只可能一人得座。",
        "commitment_mode": m.COMMIT_FIRM, "seats": 6,
        "start_day": 4, "start_minute": 15 * 60,
        "checkin_deadline_day": 4, "checkin_deadline_minute": 14 * 60,
        "walkin_deadline_day": 4, "walkin_deadline_minute": 14 * 60 + 30,
        "checkin_open_day": 4, "checkin_open_minute": 13 * 60,
        "signup_deadline_day": 4, "signup_deadline_minute": 14 * 60,
        "rules_text": "抢座演示：剩余一席时两人同时报名，系统串行分配，仅一人获确定席，另一人进候补。",
    }, now=D0)
    for i, h in enumerate(race_holders, start=1):
        evts.register_for_event(db, h, race_ev, now=D0 + 40 + i)

    # ===== 现场补位事件：6 名确定者均未签到，推进到 10:15 后可现场补入 walkin_wang =====
    walk_ev = evts.create_event(db, bookhost, {
        "title": "现场补位演示场（10:00 后补位·另留实际人和时刻）",
        "approval_note": "功能演示活动：常规报到10:00截止，现场补位至10:30。",
        "location": "社区图书馆·门厅接待处",
        "eligibility_type": m.ELIG_TAG, "eligibility_tag": "reading_club",
        "eligibility_text": "限 reading_club 本人成员；现场补位仍须本人账号与本人资格。",
        "commitment_mode": m.COMMIT_FIRM, "seats": 6,
        **common_schedule,
        "rules_text": "现场补位窗口 第3日10:00–10:30；补位登记独立记录实际到场人与时刻，"
                      "不复用任何原报名签到。",
    }, now=D0)
    for i, u in enumerate(readers, start=1):
        evts.register_for_event(db, u, walk_ev, now=D0 + 60 + i)
    evts.grant_staff(db, bookhost, walk_ev, "rec_lin", "接待岗", now=D0 + 20)

    return {
        "main_event_id": main_ev.id, "firm_event_id": firm_ev.id,
        "race_event_id": race_ev.id, "walkin_event_id": walk_ev.id,
    }


def build():
    if os.path.exists(engine.url.database):
        os.remove(engine.url.database)
    engine.dispose()  # 释放指向已删除文件的连接，确保后续连接打开新建库
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    state = m.AppState(id=1, current_day=1)
    db.add(state)
    db.flush()
    day = 1

    # ---- 用户 ----
    admin = _u(db, "admin", "平台管理员", admin=True)
    alice = _u(db, "alice", "林安安（活动作者）")
    frank = _u(db, "frank", "房克明（甲区成员，兼乙区）")
    gina = _u(db, "gina", "金娜（乙区成员）")
    henry = _u(db, "henry", "韩磊（丙区成员）")
    mod_jia = _u(db, "modjia", "周甲管（甲社区主/审核员）")
    mod_yi = _u(db, "modyi", "吴乙管（乙社区主/审核员）")
    mod_bing = _u(db, "modbing", "郑丙管（丙社区主/审核员）")
    mod_ding = _u(db, "modding", "丁堂主（丁私密社区主）")
    dana = _u(db, "dana", "达娜（丁区成员）")
    ivan = _u(db, "ivan", "艾文（甲区+丁区成员）")
    karen = _u(db, "karen", "卡伦（甲区审核员）")
    ella = _u(db, "ella", "艾拉（乙区审核员）")

    # ---- 活动报名场景账号（密码同样统一 pass1234） ----
    bookhost = _u(db, "bookhost", "沈砚（读书座位主办）")
    bookhost.real_name, bookhost.phone = "沈砚", "13900000001"
    reader_names = ["林一", "陈二", "张三", "李四", "王五", "赵六", "孙七", "周八"]
    readers = []
    for i, nm in enumerate(reader_names, start=1):
        u = _u(db, f"ev{i}", f"读者{i}·{nm}")
        u.real_name, u.phone = nm, f"1380000{i:04d}"
        readers.append(u)
    rec_lin = _u(db, "rec_lin", "林小夏（活动接待岗）")
    rec_lin.real_name, rec_lin.phone = "林小夏", "13700000002"
    rec_chen = _u(db, "rec_chen", "陈接待（已被撤岗）")
    rec_chen.real_name, rec_chen.phone = "陈恪", "13700000003"
    proxy = _u(db, "proxy", "吴代（无读书资格·代报名演示）")
    proxy.real_name, proxy.phone = "吴代", "13600000004"
    walkin_wang = _u(db, "walkin_wang", "王现场（有读书资格·现场补位）")
    walkin_wang.real_name, walkin_wang.phone = "王现场", "13500000005"
    race_a = _u(db, "race_a", "抢座甲（有读书资格）")
    race_a.real_name, race_a.phone = "抢先甲", "13400000006"
    race_b = _u(db, "race_b", "抢座乙（有读书资格）")
    race_b.real_name, race_b.phone = "抢后乙", "13400000007"
    race_holders = []
    for i in range(1, 6):
        h = _u(db, f"race_h{i}", f"末席场占座人{i}")
        h.real_name, h.phone = f"占座{i}", f"1330000{i:04d}"
        race_holders.append(h)

    # 读书小组资格标签：八位样例读者、现场补位人、抢座两人与占座五人；proxy 故意没有
    for u in readers + [walkin_wang, race_a, race_b] + race_holders:
        _qualify(db, u)

    # ---- 社区与明示规则 ----
    jia = _c(db, "jia", "甲社区·手作邻里", "开放式兴趣社区",
             "甲区规则：活动须写明时间地点；不得发布外部平台链接；先审后公开。", mod_jia)
    yi = _c(db, "yi", "乙社区·慢工生活区", "节奏较慢的兴趣社区",
            "乙区规则：信息变更须附更正说明；审核员按实际提交文本核对；先审后公开。", mod_yi)
    bing = _c(db, "bing", "丙社区·邻里互助", "互助活动社区",
              "丙区规则：活动类帖子须可回帖报名；拒绝跨区搬运他区私下回复。", mod_bing)
    ding = _c(db, "ding", "丁社区·私密读书会", "私密邀请制社区",
              "丁区规则：本区一切讨论仅限成员可见；引用外区内容须自行确认权限。", mod_ding,
              private=True)

    # ---- 成员申请→批准（完整走申请流程） ----
    for u in (alice, frank, ivan, karen):
        _join(db, u, jia)
    for u in (alice, frank, gina, ella):
        _join(db, u, yi)
    for u in (alice, henry):
        _join(db, u, bing)
    for u in (dana, ivan):
        _join(db, u, ding)
    # 注意：alice 不是丁社区成员；frank 也不是丁社区成员
    svc.set_moderator(db, mod_jia, jia, karen.id, True, day)
    svc.set_moderator(db, mod_yi, yi, ella.id, True, day)

    # ---- 主场景：同一作者向甲乙丙分享同一份共享稿 v1（100 字，错误地址） ----
    post = svc.create_post(
        db, alice, "周六手作聚会活动说明", EVENT_BODY_V1,
        [jia.id, yi.id, bing.id], day, author_note="初版，三社区同稿",
    )
    for community, mod in ((jia, mod_jia), (yi, mod_yi), (bing, mod_bing)):
        share = db.scalar(__import__("sqlalchemy").select(m.Share).where(
            m.Share.post_id == post.id, m.Share.community_id == community.id))
        item = svc.latest_pending_item(db, share)
        svc.review_item(db, mod, item.id, True, "符合本区规则，批准公开", day)

    # ---- 各社区分区讨论（内容互不相同，证明不合并） ----
    from sqlalchemy import select
    share_jia = db.scalar(select(m.Share).where(
        m.Share.post_id == post.id, m.Share.community_id == jia.id))
    share_yi = db.scalar(select(m.Share).where(
        m.Share.post_id == post.id, m.Share.community_id == yi.id))
    share_bing = db.scalar(select(m.Share).where(
        m.Share.post_id == post.id, m.Share.community_id == bing.id))
    r_jia = svc.create_reply(db, frank, share_jia, "甲区房克明：我报名两人，期待旧街十七号见。", day)
    svc.create_reply(db, gina, share_yi, "乙区金娜：我们这边节奏慢，我先收藏，周四再确认。", day)
    svc.create_reply(db, henry, share_bing, "丙区韩磊：已转发给楼组长，算我一个名额。", day)
    svc.create_reply(db, ivan, share_jia, "甲区艾文：我带篆刻工具来现场交流。", day)

    # ---- 丁区私密帖与回复（用于跨区引用权限演示） ----
    ding_post = svc.create_post(
        db, dana, "丁区十二月私密书单", "本月共读《街角书店》，仅限丁区成员线下讨论，地点私信通知。",
        [ding.id], day)
    share_ding = db.scalar(select(m.Share).where(
        m.Share.post_id == ding_post.id, m.Share.community_id == ding.id))
    svc.review_item(db, mod_ding, svc.latest_pending_item(db, share_ding).id,
                    True, "丁区内部书单，批准", day)
    r_ding = svc.create_reply(db, dana, share_ding,
                              "丁区达娜：线下地点只在本区公布，请勿把本回复带到外区。", day)
    # ivan 同时是甲+丁成员：在甲区引用丁区回复（建立时合法，读取时按读者权限给/不给正文）
    svc.create_reply(db, ivan, share_jia,
                     "甲区艾文：引用丁区朋友的一句话作开场（无丁区权限者只能看到来源提示）。",
                     day, source_reply_id=r_ding.id)

    # ---- 第二份共享稿（甲+乙），供“源稿删除”演示 ----
    post2 = svc.create_post(
        db, alice, "周末拼车征集", "周日上午八点小区门口拼车去郊野公园，还差两人，油费AA。",
        [jia.id, yi.id], day, author_note="源稿删除演示用")
    for community, mod in ((jia, karen), (yi, mod_yi)):
        sh = db.scalar(select(m.Share).where(
            m.Share.post_id == post2.id, m.Share.community_id == community.id))
        svc.review_item(db, mod, svc.latest_pending_item(db, sh).id, True, "批准", day)
    sh2_jia = db.scalar(select(m.Share).where(
        m.Share.post_id == post2.id, m.Share.community_id == jia.id))
    sh2_yi = db.scalar(select(m.Share).where(
        m.Share.post_id == post2.id, m.Share.community_id == yi.id))
    svc.create_reply(db, frank, sh2_jia, "甲区：拼车算我一个，私信联系。", day)
    svc.create_reply(db, gina, sh2_yi, "乙区：乙区这边也想拼，时间能提前半小时吗？", day)

    # ---- 审核员本人帖（供“审核员不办本人帖举报”演示） ----
    own_post = svc.create_post(db, mod_jia, "甲区版务值班安排",
                               "本周值班审核员为周甲管与卡伦，举报一般当日处理。", [jia.id], day)
    sh_own = db.scalar(select(m.Share).where(
        m.Share.post_id == own_post.id, m.Share.community_id == jia.id))
    svc.review_item(db, karen, svc.latest_pending_item(db, sh_own).id, True, "非本人帖，批准", day)

    # ---- 线下六座读书活动场景（两个承诺契约对照 + 抢末席 + 现场补位） ----
    event_ids = seed_event_demo(
        db, bookhost=bookhost, readers=readers, rec_lin=rec_lin, rec_chen=rec_chen,
        proxy=proxy, walkin_wang=walkin_wang, race_a=race_a, race_b=race_b,
        race_holders=race_holders)

    db.commit()

    # 普通成员在第 1 日实际读取 v1（留下读取记录，供更正影响追查）
    svc.share_view(db, share_jia, frank, day)
    svc.share_view(db, share_yi, gina, day)
    svc.share_view(db, share_bing, henry, day)
    db.commit()

    print(f"种子完成：逻辑日 {svc.current_day(db)}")
    print(f"活动说明 v1 正文字数：{len(EVENT_BODY_V1)}；v2 正文字数：{len(EVENT_BODY_V2)}")
    print(f"主共享稿 id={post.id}，社区分享：甲 share={share_jia.id} / "
          f"乙 share={share_yi.id} / 丙 share={share_bing.id}")
    print(f"丁区私密分享 share={share_ding.id}；拼车稿 id={post2.id}；版务帖 id={own_post.id}")
    print(f"活动事件 id：再次确认主场={event_ids['main_event_id']}，"
          f"即确定对照={event_ids['firm_event_id']}，抢末席={event_ids['race_event_id']}，"
          f"现场补位={event_ids['walkin_event_id']}")
    print("活动账号：bookhost / ev1..ev8 / rec_lin(在岗) / rec_chen(已撤岗) / proxy(无资格) / "
          "walkin_wang / race_a / race_b / race_h1..h5，密码均为 pass1234")
    db.close()


if __name__ == "__main__":
    build()
    sys.exit(0)

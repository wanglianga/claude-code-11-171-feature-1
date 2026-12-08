"""ORM 模型：所有时间字段均为逻辑日历（整数日 + 当日分钟），不使用真实时间戳。"""
from sqlalchemy import (
    Integer, String, Text, Boolean, ForeignKey, UniqueConstraint, JSON, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, Any
from .database import Base


# ---- 枚举常量（字符串存储，便于 SQLite 与审计阅读） ----
MEMBERSHIP_PENDING = "pending"
MEMBERSHIP_APPROVED = "approved"
MEMBERSHIP_REJECTED = "rejected"
MEMBERSHIP_REMOVED = "removed"

ROLE_MEMBER = "member"
ROLE_MODERATOR = "moderator"

POST_ACTIVE = "active"
POST_DELETED = "deleted"

SHARE_PENDING = "pending"          # 本区尚未批准任何版本
SHARE_ACTIVE = "active"            # 已有批准版本，本区公开
SHARE_WITHDRAWN = "withdrawn"      # 作者撤回本区分享
SHARE_SUSPENDED = "suspended"      # 成员资格被撤，版务停用
SHARE_SOURCE_DELETED = "source_deleted"  # 来源共享稿被作者删除

REVIEW_PENDING = "pending"
REVIEW_APPROVED = "approved"
REVIEW_REJECTED = "rejected"
REVIEW_SUPERSEDED = "superseded"    # 作者又提交新版本，旧待审项作废
REVIEW_CANCELLED = "cancelled"      # 分享撤回/资格移除/源稿删除

REPLY_ACTIVE = "active"
REPLY_WITHDRAWN = "withdrawn"
REPLY_REMOVED = "removed"

REPORT_OPEN = "open"
REPORT_RESOLVED = "resolved"
REPORT_DISMISSED = "dismissed"

# ---- 活动报名/到场：承诺契约与状态常量 ----
# 契约 A：合格报名即占确定名额（firm）
# 契约 B：先给候选范围，约定时点再次确认才转确定（reconfirm）
COMMIT_FIRM = "firm"
COMMIT_RECONFIRM = "reconfirm"
COMMIT_MODES = (COMMIT_FIRM, COMMIT_RECONFIRM)

EVENT_OPEN = "open"
EVENT_CANCELLED = "cancelled"

ELIG_TAG = "tag"                  # 须持有指定资格标签（UserQualification）
ELIG_COMMUNITY = "community"      # 须为指定社区在册成员
ELIG_OPEN = "open"                # 不设额外资格（仍须本人账号报名）

# 报名记录状态
REG_WAITLIST = "waitlist"              # 候补排队，尚未收到/未响应邀约
REG_CANDIDATE = "candidate"            # 再次确认契约：前 N 名获得候选范围
REG_CONFIRMED = "confirmed"             # 确定名额（含候补接受、变更后重确认）
REG_CHANGE_PENDING = "change_pending"  # 主办变更地点/主时间后，待本人重确认
REG_CANCELLED = "cancelled"            # 报名终止（本人退出或主办取消，cancel_source 区分）
REG_LAPSED = "lapsed"                  # 再次确认/变更重确认超时未回应，释放保留
REG_PASSED = "passed"                  # 候补邀约超时/拒绝，按顺序顺延下一人
REG_NO_SHOW = "no_show"                # 报到时限过后仍未签到的结算事实（非自动出席）

REG_ACTIVE_HELD = (REG_CANDIDATE, REG_CONFIRMED, REG_CHANGE_PENDING)
REG_TERMINAL = (REG_CANCELLED, REG_LAPSED, REG_PASSED, REG_NO_SHOW)

# 候补邀约状态
INV_OFFERED = "offered"
INV_ACCEPTED = "accepted"
INV_DECLINED = "declined"
INV_EXPIRED = "expired"
INV_CANCELLED = "cancelled"

STAFF_ACTIVE = "active"
STAFF_REVOKED = "revoked"

CHECKIN_QR = "qr"
CHECKIN_MANUAL = "manual"
CHECKIN_WALKIN = "walkin"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # 活动报名用的本人实名与联系电话（仅在报名快照与接待名册中按权限可见）
    real_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)


class Community(Base):
    __tablename__ = "communities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    # 本社区明示审核规则，审核页原样展示
    rules: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    created_day: Mapped[int] = mapped_column(Integer)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("community_id", "user_id", name="uq_membership"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(16), default=ROLE_MEMBER)
    status: Mapped[str] = mapped_column(String(16), default=MEMBERSHIP_PENDING, index=True)
    applied_day: Mapped[int] = mapped_column(Integer)
    decided_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decided_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AppState(Base):
    """单行表，保存逻辑日历当前日与当日分钟（clock_minute 为 0..1439 的时分）。"""
    __tablename__ = "app_state"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    current_day: Mapped[int] = mapped_column(Integer, default=1)
    clock_minute: Mapped[int] = mapped_column(Integer, default=9 * 60)


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    token: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_day: Mapped[int] = mapped_column(Integer)


class Post(Base):
    """共享稿（作者正文的唯一来源，多个社区分享同一份正文）。"""
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(256))
    created_day: Mapped[int] = mapped_column(Integer)
    source_status: Mapped[str] = mapped_column(String(16), default=POST_ACTIVE, index=True)
    deleted_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    delete_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # 已确认旧稿有误时的“待更正”状态：对所有尚未批到修复版本的社区立即生效
    error_notice_active: Mapped[bool] = mapped_column(Boolean, default=False)
    error_notice_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_notice_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fix_version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("post_versions.id"), nullable=True)

    versions: Mapped[list["PostVersion"]] = relationship(
        back_populates="post", order_by="PostVersion.version_no",
        foreign_keys="PostVersion.post_id",
    )
    shares: Mapped[list["Share"]] = relationship(back_populates="post")


class PostVersion(Base):
    """共享稿的一次成稿（commit）。作者只改这一份，各社区分别审批。"""
    __tablename__ = "post_versions"
    __table_args__ = (UniqueConstraint("post_id", "version_no", name="uq_version_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text)
    author_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 本版本声明修复已确认错误（触发待更正说明）
    supersedes_error: Mapped[bool] = mapped_column(Boolean, default=False)
    created_day: Mapped[int] = mapped_column(Integer)

    post: Mapped[Post] = relationship(back_populates="versions",
                                      foreign_keys=[post_id])


class Share(Base):
    """共享稿在某一社区的分区分享记录，各保本区讨论与审批。"""
    __tablename__ = "shares"
    __table_args__ = (UniqueConstraint("post_id", "community_id", name="uq_share"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"), index=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=SHARE_PENDING, index=True)
    created_day: Mapped[int] = mapped_column(Integer)
    status_day: Mapped[int] = mapped_column(Integer)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    post: Mapped[Post] = relationship(back_populates="shares")
    review_items: Mapped[list["ReviewItem"]] = relationship(
        back_populates="share", order_by="ReviewItem.id"
    )


class ReviewItem(Base):
    """逐区、逐版本审批项。snapshot 字段固定提交时实际文本，审批以该文本为准。"""
    __tablename__ = "review_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id"), index=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"), index=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"), index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("post_versions.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=REVIEW_PENDING, index=True)
    submitted_day: Mapped[int] = mapped_column(Integer)
    decided_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decided_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot_title: Mapped[str] = mapped_column(String(256))
    snapshot_body: Mapped[str] = mapped_column(Text)

    share: Mapped[Share] = relationship(back_populates="review_items")


class Reply(Base):
    """分区讨论回复，只在所属社区可见。"""
    __tablename__ = "replies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id"), index=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    body: Mapped[str] = mapped_column(Text)
    created_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=REPLY_ACTIVE, index=True)
    status_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    quote: Mapped[Optional["ReplyQuote"]] = relationship(
        back_populates="reply", uselist=False, cascade="all, delete-orphan",
        foreign_keys="ReplyQuote.reply_id",
    )


class ReplyQuote(Base):
    """对某条回复的引用。读取时按当前读者对来源社区的权限决定是否给正文。"""
    __tablename__ = "reply_quotes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reply_id: Mapped[int] = mapped_column(ForeignKey("replies.id"), unique=True)
    source_reply_id: Mapped[int] = mapped_column(ForeignKey("replies.id"), index=True)
    source_community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"))
    snapshot_body: Mapped[str] = mapped_column(Text)
    snapshot_author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_day: Mapped[int] = mapped_column(Integer)

    reply: Mapped[Reply] = relationship(back_populates="quote",
                                        foreign_keys=[reply_id])


class Report(Base):
    """举报。原因与举报人仅本社区必要版务可见。"""
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id"), index=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    target_type: Mapped[str] = mapped_column(String(16))   # share / reply
    target_id: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(256))
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=REPORT_OPEN, index=True)
    handled_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    handled_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mod_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Notification(Base):
    """按用户私有通知；只可能来自该用户有权限的社区或其本人内容。"""
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    community_id: Mapped[Optional[int]] = mapped_column(ForeignKey("communities.id"), nullable=True)
    type: Mapped[str] = mapped_column(String(48))
    text: Mapped[str] = mapped_column(Text)
    ref_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    ref_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_day: Mapped[int] = mapped_column(Integer)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditEvent(Base):
    """通用版务/系统审计，保证作者承诺、审核理由与处置均可追查。"""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    community_id: Mapped[Optional[int]] = mapped_column(ForeignKey("communities.id"), nullable=True, index=True)
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    day: Mapped[int] = mapped_column(Integer, index=True)
    post_id: Mapped[Optional[int]] = mapped_column(ForeignKey("posts.id"), nullable=True)
    share_id: Mapped[Optional[int]] = mapped_column(ForeignKey("shares.id"), nullable=True)
    event_id: Mapped[Optional[int]] = mapped_column(ForeignKey("events.id"), nullable=True, index=True)


class ReadEvent(Base):
    """普通成员实际读取记录：读到的是哪个分享的哪个批准版本。"""
    __tablename__ = "read_events"
    __table_args__ = (UniqueConstraint("user_id", "share_id", "version_id", name="uq_read"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id"), index=True)
    version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("post_versions.id"), nullable=True)
    day: Mapped[int] = mapped_column(Integer)


# ===================== 线下活动报名与到场办理 =====================

class UserQualification(Base):
    """成员持有的活动资格标签（如 reading_club 读书小组资格）。"""
    __tablename__ = "user_qualifications"
    __table_args__ = (UniqueConstraint("user_id", "tag", name="uq_user_qual_tag"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    tag: Mapped[str] = mapped_column(String(64), index=True)
    granted_day: Mapped[int] = mapped_column(Integer)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Event(Base):
    """主办发布的免费线下活动：地点/时段/资格/座位/出席规则均为已获社区批准的明示内容。

    所有时点均为绝对逻辑分钟（current_day*1440 + clock_minute 同一标尺）。
    commitment_mode 决定名额承诺契约，一个活动只落实一种契约。
    """
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(256))
    host_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # 社区批准依据（主办对“已获社区批准”的明示说明，落审计可追查）
    approval_note: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(256))
    # 资格规则
    eligibility_type: Mapped[str] = mapped_column(String(16), default=ELIG_TAG)
    eligibility_tag: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    eligibility_community_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("communities.id"), nullable=True)
    eligibility_text: Mapped[str] = mapped_column(Text, default="")
    # 承诺契约与座位
    commitment_mode: Mapped[str] = mapped_column(String(16), default=COMMIT_RECONFIRM)
    seats: Mapped[int] = mapped_column(Integer, default=6)
    # 关键时点（绝对逻辑分钟）
    start_min: Mapped[int] = mapped_column(Integer)                 # 活动开始（样例第3日 11:00）
    checkin_open_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    checkin_deadline_min: Mapped[int] = mapped_column(Integer)    # 常规报到截止（第3日 10:00）
    walkin_deadline_min: Mapped[int] = mapped_column(Integer)     # 现场补位截止（第3日 10:30）
    reconfirm_deadline_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 再次确认截止（第2日）
    signup_deadline_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    invite_ttl_minutes: Mapped[int] = mapped_column(Integer, default=60)  # 候补邀约有效时长
    rules_text: Mapped[str] = mapped_column(Text, default="")
    # 生命周期与变更版本
    status: Mapped[str] = mapped_column(String(16), default=EVENT_OPEN, index=True)
    created_min: Mapped[int] = mapped_column(Integer, default=0)
    schedule_version: Mapped[int] = mapped_column(Integer, default=1)  # 改地点/主时间即 +1
    qr_token: Mapped[str] = mapped_column(String(64), unique=True)     # 接待台二维码令牌，变更即轮换
    cancelled_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    registrations: Mapped[list["EventRegistration"]] = relationship(
        back_populates="event", order_by="EventRegistration.apply_order")
    staff: Mapped[list["EventStaff"]] = relationship(back_populates="event")


class EventRegistration(Base):
    """个人报名记录：一人对一活动一行；姓名/联系方式为报名快照，仅接待岗可见。"""
    __tablename__ = "event_registrations"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_event_reg_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    contact_name: Mapped[str] = mapped_column(String(64))
    contact_phone: Mapped[str] = mapped_column(String(32), default="")
    apply_order: Mapped[int] = mapped_column(Integer)   # 明确申请顺序（并发分配后单调）
    source: Mapped[str] = mapped_column(String(16), default="direct")  # direct / waitlist / walkin
    status: Mapped[str] = mapped_column(String(20), default=REG_WAITLIST, index=True)
    applied_min: Mapped[int] = mapped_column(Integer)
    candidate_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    confirmed_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    checked_in_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    lapsed_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cancelled_at_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cancel_source: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # self / host
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 个人签到码：每次获得/重确认确定席时签发；活动变更时轮换并抬版本，旧二维码立即失效
    checkin_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    code_version: Mapped[int] = mapped_column(Integer, default=0)
    reconfirm_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    event: Mapped[Event] = relationship(back_populates="registrations")
    checkin: Mapped[Optional["EventCheckIn"]] = relationship(
        back_populates="registration", uselist=False, cascade="all, delete-orphan")
    invites: Mapped[list["WaitlistInvite"]] = relationship(
        back_populates="registration", order_by="WaitlistInvite.id")


class WaitlistInvite(Base):
    """候补补位邀约：按申请顺序逐个发放，同一活动同一时刻至多一个 offered。"""
    __tablename__ = "event_waitlist_invites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("event_registrations.id"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default=INV_OFFERED, index=True)
    offered_min: Mapped[int] = mapped_column(Integer)
    expires_min: Mapped[int] = mapped_column(Integer)
    responded_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    result_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    registration: Mapped[EventRegistration] = relationship(back_populates="invites")


class EventStaff(Base):
    """活动接待岗：主办授予/撤销；权限每次请求实时查库，撤权后旧页面操作立即 403。"""
    __tablename__ = "event_staff"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_event_staff_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="reception")
    status: Mapped[str] = mapped_column(String(16), default=STAFF_ACTIVE, index=True)
    granted_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    granted_min: Mapped[int] = mapped_column(Integer, default=0)
    revoked_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    event: Mapped[Event] = relationship(back_populates="staff")


class EventQualificationException(Base):
    """主办对人工资格例外的书面说明：只放行该用户报名本活动，绝不改顺序、不插队。"""
    __tablename__ = "event_qualification_exceptions"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_event_exception_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    granted_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    granted_min: Mapped[int] = mapped_column(Integer)


class EventCheckIn(Base):
    """实际签到事实：一条报名至多一条；记录实际到场人与办理接待、逻辑时刻与方式。

    已签到记录不可被另一人复用/顶替；现场补位同样在此留实际人和时刻。
    """
    __tablename__ = "event_checkins"
    __table_args__ = (UniqueConstraint("registration_id", name="uq_checkin_reg"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("event_registrations.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # 实际到场人
    staff_id: Mapped[int] = mapped_column(ForeignKey("users.id"))             # 办理接待
    minute: Mapped[int] = mapped_column(Integer)
    day: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default=CHECKIN_MANUAL)
    code_version_seen: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    registration: Mapped[EventRegistration] = relationship(back_populates="checkin")

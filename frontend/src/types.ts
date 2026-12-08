// 后端 API 类型定义（与 backend/app/serializers.py 对齐）
export interface User {
  id: number
  username: string
  display_name: string
  is_platform_admin: boolean
  real_name?: string | null
  phone?: string | null
}

// ---------- 线下活动报名与到场 ----------
export interface TimePoint {
  at_min: number | null
  day: number | null
  minute: number | null
  time: string | null
  label: string | null
}

export interface ClockState {
  current_day: number
  clock_minute: number
  time: string
  now_min: number
  label: string
}

export interface EventInvite {
  id: number
  registration_id: number
  status: 'offered' | 'accepted' | 'declined' | 'expired' | 'cancelled' | string
  status_text: string
  offered: TimePoint
  expires: TimePoint
  responded: TimePoint | null
  remaining_minutes: number
  is_expired_now: boolean
  token: string
}

export interface CheckinInfo {
  id: number
  minute: number
  day: number
  at: TimePoint
  source: 'qr' | 'manual' | 'walkin' | string
  staff: User | null
  actual_user: User
}

export interface EventRegistration {
  id: number
  event_id: number
  user_id: number
  user: User
  apply_order: number
  source: 'direct' | 'waitlist' | 'walkin' | string
  status: string
  status_text: string
  queue_position: number | null
  applied: TimePoint
  candidate_at: TimePoint | null
  confirmed_at: TimePoint | null
  checked_in_at: TimePoint | null
  lapsed_at: TimePoint | null
  cancelled_at: TimePoint | null
  cancel_source: 'self' | 'host' | null
  cancel_reason: string | null
  reconfirm_note: string | null
  code_version: number
  has_checkin: boolean
  contact_name?: string | null
  contact_phone?: string | null
  checkin_qr_payload?: string | null
  checkin_code?: string | null
  invite: EventInvite | null
  checkin: CheckinInfo | null
}

export interface EventCounts {
  seats: number
  held: number
  confirmed: number
  candidate: number
  change_pending: number
  waitlist: number
  checked_in: number
  cancelled: number
  lapsed: number
  passed: number
  no_show: number
  remaining: number
}

export type CommitMode = 'firm' | 'reconfirm'
export type EligibilityType = 'tag' | 'community' | 'open'

export interface EventItem {
  id: number
  title: string
  host: User
  approval_note: string
  location: string
  eligibility_type: EligibilityType
  eligibility_tag: string | null
  eligibility_community_id: number | null
  eligibility_community_name: string | null
  eligibility_text: string
  commitment_mode: CommitMode
  commitment_text: string
  seats: number
  start: TimePoint
  checkin_open: TimePoint | null
  checkin_deadline: TimePoint
  walkin_deadline: TimePoint
  reconfirm_deadline: TimePoint | null
  signup_deadline: TimePoint | null
  invite_ttl_minutes: number
  rules_text: string
  status: 'open' | 'cancelled' | string
  schedule_version: number
  created: TimePoint
  cancelled: TimePoint | null
  cancel_reason: string | null
  counts: EventCounts
  now: ClockState
  my_staff_role: 'host' | 'reception' | null
  can_manage: boolean
  can_checkin: boolean
  my_registration: EventRegistration | null
  desk_qr_payload?: string
  desk_qr_token?: string
  staff_count?: number
  exception_count?: number
}

export interface EventStaffRow {
  id: number
  user: User
  role: string
  status: 'active' | 'revoked' | string
  reason: string | null
  granted: TimePoint | null
  revoked: TimePoint | null
  granted_by: User | null
  revoked_by: User | null
}

export interface EventExceptionRow {
  id: number
  user: User
  reason: string
  granted: TimePoint
  granted_by: User
}

export interface EventRoster {
  event: EventItem
  registrations: EventRegistration[]
}

export interface EventCreatePayload {
  title: string
  approval_note: string
  location: string
  eligibility_type: EligibilityType
  eligibility_tag?: string | null
  eligibility_community_id?: number | null
  eligibility_text: string
  commitment_mode: CommitMode
  seats: number
  start_day: number
  start_minute: number
  checkin_deadline_day: number
  checkin_deadline_minute: number
  walkin_deadline_day: number
  walkin_deadline_minute: number
  reconfirm_deadline_day?: number | null
  reconfirm_deadline_minute?: number | null
  signup_deadline_day?: number | null
  signup_deadline_minute?: number | null
  checkin_open_day?: number | null
  checkin_open_minute?: number | null
  invite_ttl_minutes: number
  rules_text: string
}

export interface MembershipInfo {
  status: 'pending' | 'approved' | 'rejected' | 'removed'
  role: 'member' | 'moderator'
  applied_day: number
  decided_day: number | null
  decision_reason: string | null
}

export interface Community {
  id: number
  slug: string
  name: string
  description: string
  rules: string
  owner_id: number
  is_private: boolean
  created_day: number
  my_membership: MembershipInfo | null
  my_role: string | null
}

export interface MemberRow {
  membership_id: number
  user: User
  role: 'member' | 'moderator'
  status: string
  applied_day: number
  decided_day: number | null
  decision_reason: string | null
  is_owner: boolean
}

export interface Version {
  id: number
  version_no: number
  title: string
  body: string
  author_note: string | null
  supersedes_error: boolean
  created_day: number
}

export interface ShareSummary {
  share_id: number
  community_id: number
  community_name: string
  community_is_private: boolean
  post_id: number
  status: string
  status_day: number
  status_note: string | null
  own_approved_version_no: number | null
  current_commit_version_no: number | null
  pending_version_no: number | null
  can_view: boolean
}

export interface PostDetail {
  id: number
  author: User
  title: string
  created_day: number
  source_status: 'active' | 'deleted'
  deleted_day: number | null
  delete_reason: string | null
  error_notice_active: boolean
  error_notice_text: string | null
  error_notice_day: number | null
  fix_version_no: number | null
  latest_version_no: number
  current_commit_version_no: number | null
  is_mine: boolean
  versions: Version[] | null
  shares: ShareSummary[]
}

export interface ErrorNotice {
  text: string
  marked_day: number
  fix_version_no: number
  shown_version_no: number
}

export interface ShareView {
  share_id: number
  community_id: number
  community_name: string
  community_is_private: boolean
  post_id: number
  author_id: number
  status: string
  status_day: number
  status_note: string | null
  source_status: string
  deleted_day: number | null
  delete_reason: string | null
  own_approved_version: number | null
  current_commit_version: number | null
  pending_version_no: number | null
  display_mode: 'hidden' | 'full' | 'error_notice' | 'readonly_snapshot'
  title: string | null
  body: string | null
  error_notice: ErrorNotice | null
  placeholder: string | null
  approved_version?: number
  post: { id: number; author: User; is_mine: boolean; source_status: string }
  day: number
}

export interface QuoteView {
  source_reply_id: number
  source_community_id: number
  source_community_name: string
  source_community_is_private: boolean
  has_access: boolean
  body: string | null
  source_status: string
  hint: string | null
}

export interface Reply {
  id: number
  share_id: number
  community_id: number
  author: User
  body: string | null
  created_day: number
  status: 'active' | 'withdrawn' | 'removed'
  status_day: number | null
  reason: string | null
  is_mine: boolean
  quote: QuoteView | null
}

export interface ReviewItem {
  id: number
  share_id: number
  community_id: number
  version_id: number
  version_no: number
  status: 'pending' | 'approved' | 'rejected' | 'superseded' | 'cancelled'
  submitted_day: number
  decided_day: number | null
  decided_by: User | null
  reason: string | null
  snapshot_title: string
  snapshot_body: string
  snapshot_matches_version: boolean
  post_id: number
  author: User
  is_self_post: boolean
}

export interface Report {
  id: number
  community_id: number
  target_type: 'share' | 'reply'
  target_id: number
  reason: string
  detail: string | null
  created_day: number
  status: 'open' | 'resolved' | 'dismissed'
  handled_day: number | null
  mod_note: string | null
  reporter?: User
  handled_by?: User | null
}

export interface Notification {
  id: number
  type: string
  text: string
  community_id: number | null
  ref_type: string | null
  ref_id: number | null
  created_day: number
  is_read: boolean
}

export interface SearchHit {
  kind: 'post' | 'reply'
  community_id: number
  community_name: string
  share_id: number
  post_id?: number
  reply_id?: number
  title: string
  version_no: number | null
  snippet: string
}

export interface AuditEvent {
  id: number
  day: number
  action: string
  actor: User | null
  community_id: number | null
  post_id: number | null
  share_id: number | null
  details: Record<string, unknown>
}

export interface ReadEvent {
  id: number
  day: number
  community_name: string
  share_id: number
  post_id: number
  post_title: string | null
  version_no: number | null
}

import { useMemo, useState } from 'react'
import { useAsync, useAuth, useRouter, useToast } from '../state'
import { endpoints } from '../api'
import type { Community, EventCreatePayload, EventItem } from '../types'
import ClockPanel from '../components/ClockPanel'
import { modeBadge, regBadge, tp, minuteToHHMM, defaultSchedule } from '../eventUi'

function TimeField({ label, day, minute, onDay, onTime, optional }: {
  label: string
  day: number
  minute: number
  onDay: (d: number) => void
  onTime: (m: number) => void
  optional?: boolean
}) {
  return (
    <div className="time-field">
      <label>{label}{optional ? '（可空）' : ''}</label>
      <div className="row">
        <span className="small-text muted">第</span>
        <input type="number" min={0} className="w-day" value={day}
          onChange={(e) => onDay(parseInt(e.target.value || '0', 10))} />
        <span className="small-text muted">日</span>
        <input className="w-time" value={minuteToHHMM(minute)}
          onChange={(e) => {
            const [h, m] = e.target.value.split(':').map((x) => parseInt(x || '0', 10))
            if (!Number.isNaN(h) && !Number.isNaN(m)) onTime(h * 60 + m)
          }} placeholder="HH:MM" />
      </div>
    </div>
  )
}

function PublishForm({ onCreated }: { onCreated: (e: EventItem) => void }) {
  const toast = useToast()
  const { user } = useAuth()
  const clock = useAsync(() => endpoints.clock(), [user?.id])
  const comms = useAsync(() => endpoints.communities(), [])
  const d = useMemo(() => defaultSchedule(clock.data?.current_day ?? 1), [clock.data?.current_day])

  const [title, setTitle] = useState('六席线下读书座位·共读会')
  const [approvalNote, setApprovalNote] = useState('已经社区读书小组理事会批准：六个线下座位、明确时段与出席规则，资格限读书小组成员；姓名与联系方式仅提供给必要接待岗。')
  const [location, setLocation] = useState('社区图书馆一层·共读室')
  const [eligType, setEligType] = useState<'tag' | 'community' | 'open'>('tag')
  const [tag, setTag] = useState('reading_club')
  const [communityId, setCommunityId] = useState<number | ''>('')
  const [eligText, setEligText] = useState('限持有 reading_club（社区读书小组）资格标签的本人成员；只能用本人资格报名，禁止代不具备资格者报名。')
  const [mode, setMode] = useState<'reconfirm' | 'firm'>('reconfirm')
  const [seats, setSeats] = useState(6)
  const [ttl, setTtl] = useState(60)
  const [rules, setRules] = useState(
    '出席规则（主办已获社区批准）：\n1. 六个线下座位、免费活动；成员只能用本人资格报名，姓名/电话仅接待岗可见，不公开完整名单。\n' +
    '2. 再次确认契约：报名先获候选范围，约定时点前须本人再次确认才转确定席；逾期释放并按顺序邀约候补。\n' +
    '3. 活动当日 10:00 常规报到截止，候补补位签到宽限至 10:30；现场补位 10:30 截止。\n' +
    '4. 候补邀约带到期时点、逐个发放，一个候补未答前不向他人承诺同一座。\n' +
    '5. 活动前退出即释放席位并递补；已签到记录不可顶替；主办改地点/主时间须重新确认。')
  const [times, setTimes] = useState({ ...d })
  const [useReconfirm, setUseReconfirm] = useState(true)
  const [busy, setBusy] = useState(false)

  const setT = (key: keyof typeof times) => (v: number) => setTimes((t) => ({ ...t, [key]: v }))

  const submit = async () => {
    const payload: EventCreatePayload = {
      title: title.trim(), approval_note: approvalNote.trim(), location: location.trim(),
      eligibility_type: eligType,
      eligibility_tag: eligType === 'tag' ? tag.trim() : null,
      eligibility_community_id: eligType === 'community' && communityId !== '' ? Number(communityId) : null,
      eligibility_text: eligText.trim(),
      commitment_mode: mode, seats,
      start_day: times.start_day, start_minute: times.start_minute,
      checkin_deadline_day: times.checkin_deadline_day, checkin_deadline_minute: times.checkin_deadline_minute,
      walkin_deadline_day: times.walkin_deadline_day, walkin_deadline_minute: times.walkin_deadline_minute,
      reconfirm_deadline_day: mode === 'reconfirm' && useReconfirm ? times.reconfirm_deadline_day : null,
      reconfirm_deadline_minute: mode === 'reconfirm' && useReconfirm ? times.reconfirm_deadline_minute : null,
      signup_deadline_day: times.signup_deadline_day, signup_deadline_minute: times.signup_deadline_minute,
      checkin_open_day: times.checkin_open_day, checkin_open_minute: times.checkin_open_minute,
      invite_ttl_minutes: ttl, rules_text: rules,
    }
    setBusy(true)
    try {
      const e = await endpoints.createEvent(payload)
      toast(`活动《${e.title}》已发布`)
      onCreated(e)
    } catch (e) {
      toast((e as Error).message, 'err')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel publish-form">
      <h2>发布线下活动（主办）</h2>
      <div className="notice info">
        发布即代表地点、时段、资格、座位与出席规则<strong>已获社区批准</strong>；平台不处理收费、座位优化或自动推荐。
        承诺契约二选一，成员报名前会看到所选规则。
      </div>

      <div className="grid2">
        <div>
          <label>活动标题</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
          <label>社区批准依据（必填，落审计可追查）</label>
          <textarea value={approvalNote} onChange={(e) => setApprovalNote(e.target.value)} />
          <label>地点</label>
          <input value={location} onChange={(e) => setLocation(e.target.value)} />
          <div className="row" style={{ gap: 16 }}>
            <div style={{ flex: 1 }}>
              <label>座位数</label>
              <input type="number" min={1} max={50} value={seats}
                onChange={(e) => setSeats(parseInt(e.target.value || '1', 10))} />
            </div>
            <div style={{ flex: 1 }}>
              <label>候补邀约有效时长（分钟）</label>
              <input type="number" min={1} value={ttl} onChange={(e) => setTtl(parseInt(e.target.value || '60', 10))} />
            </div>
          </div>
        </div>
        <div>
          <label>资格类型（成员只能用本人资格报名）</label>
          <select value={eligType} onChange={(e) => setEligType(e.target.value as typeof eligType)}>
            <option value="tag">资格标签（如 reading_club 读书小组）</option>
            <option value="community">指定社区在册成员</option>
            <option value="open">不设额外资格（仍须本人账号）</option>
          </select>
          {eligType === 'tag' && (
            <>
              <label>资格标签</label>
              <input value={tag} onChange={(e) => setTag(e.target.value)} className="mono" />
            </>
          )}
          {eligType === 'community' && (
            <>
              <label>资格社区</label>
              <select value={communityId} onChange={(e) => setCommunityId(e.target.value === '' ? '' : Number(e.target.value))}>
                <option value="">请选择社区</option>
                {(comms.data ?? []).map((c: Community) => (
                  <option key={c.id} value={c.id}>{c.name}{c.is_private ? '（私密）' : ''}</option>
                ))}
              </select>
            </>
          )}
          <label>资格说明（成员可见）</label>
          <textarea value={eligText} onChange={(e) => setEligText(e.target.value)} />
        </div>
      </div>

      <label>名额承诺契约（本活动只落实一种，报名前明示）</label>
      <div className="mode-pick">
        <button type="button" className={`mode-card ${mode === 'reconfirm' ? 'active' : ''}`}
          onClick={() => setMode('reconfirm')}>
          <strong>契约B · 再次确认（推荐，样例主线）</strong>
          <span>报名先获候选范围；约定时点前本人再次确认才转确定。较早清掉不回应者、候补早一日知道，但多一次回应。</span>
        </button>
        <button type="button" className={`mode-card ${mode === 'firm' ? 'active' : ''}`}
          onClick={() => setMode('firm')}>
          <strong>契约A · 报名即确定</strong>
          <span>合格报名立即占确定名额，成员早知道有位、无需额外回应；未主动退出者保到报到时限，候补较晚知道。</span>
        </button>
      </div>
      {mode === 'reconfirm' && (
        <label className="row check-row">
          <input type="checkbox" checked={useReconfirm} style={{ width: 'auto' }}
            onChange={(e) => setUseReconfirm(e.target.checked)} />
          设定再次确认截止时点（样例：第2日 18:00）
        </label>
      )}

      <div className="grid2 time-grid">
        <TimeField label="活动开始（主要时间）" day={times.start_day} minute={times.start_minute}
          onDay={setT('start_day')} onTime={setT('start_minute')} />
        <TimeField label="常规报到截止" day={times.checkin_deadline_day} minute={times.checkin_deadline_minute}
          onDay={setT('checkin_deadline_day')} onTime={setT('checkin_deadline_minute')} />
        <TimeField label="现场补位截止" day={times.walkin_deadline_day} minute={times.walkin_deadline_minute}
          onDay={setT('walkin_deadline_day')} onTime={setT('walkin_deadline_minute')} />
        <TimeField label="签到开放" day={times.checkin_open_day} minute={times.checkin_open_minute}
          onDay={setT('checkin_open_day')} onTime={setT('checkin_open_minute')} />
        {mode === 'reconfirm' && useReconfirm && (
          <TimeField label="再次确认截止" day={times.reconfirm_deadline_day} minute={times.reconfirm_deadline_minute}
            onDay={setT('reconfirm_deadline_day')} onTime={setT('reconfirm_deadline_minute')} />
        )}
        <TimeField label="报名截止" day={times.signup_deadline_day} minute={times.signup_deadline_minute}
          onDay={setT('signup_deadline_day')} onTime={setT('signup_deadline_minute')} />
      </div>

      <label>出席规则（原样展示给报名成员）</label>
      <textarea className="rules-textarea" value={rules} onChange={(e) => setRules(e.target.value)} />

      <div className="row" style={{ marginTop: 14 }}>
        <button className="primary" disabled={busy} onClick={() => void submit()}>
          {busy ? '发布中…' : '发布活动'}
        </button>
        <span className="muted small-text">发布后可在活动页变更地点/主时间（已确定者须重新确认）或取消。</span>
      </div>
    </div>
  )
}

export default function EventsPage() {
  const { user } = useAuth()
  const { go } = useRouter()
  const toast = useToast()
  const [showForm, setShowForm] = useState(false)
  const events = useAsync(() => endpoints.events(), [user?.id])
  const clock = useAsync(() => endpoints.clock(), [user?.id, events.tick])

  const reloadAll = () => { events.reload(); clock.reload() }

  return (
    <div>
      <div className="panel">
        <div className="row">
          <h2 style={{ margin: 0 }}>线下读书座位 · 活动报名与到场</h2>
          <span className="spacer" />
          <button className="primary" onClick={() => setShowForm((v) => !v)}>
            {showForm ? '收起发布表单' : '＋ 发布活动（主办）'}
          </button>
        </div>
        <p className="muted" style={{ marginBottom: 0 }}>
          六个座位不等于六人确定到场：合格报名按所选契约锁定承诺，退出/超时自动按申请顺序递补候补，
          接待岗扫码或名册签到，真实到场数逐条可查。姓名与联系方式仅接待岗可见。
        </p>
        <div style={{ marginTop: 12 }}>
          <ClockPanel clock={clock.data} onChanged={reloadAll} />
        </div>
      </div>

      {showForm && <PublishForm onCreated={(e) => { setShowForm(false); go({ name: 'event', id: e.id }) }} />}

      {events.loading && <p className="muted">加载活动中…</p>}
      {events.error && <div className="notice danger">加载失败：{events.error}</div>}

      <div className="event-list">
        {(events.data ?? []).map((e) => {
          const mb = modeBadge(e.commitment_mode)
          const mine = e.my_registration
          const rb = mine ? regBadge(mine.status) : null
          return (
            <div key={e.id} className={`panel event-card ${e.status === 'cancelled' ? 'is-cancelled' : ''}`}>
              <div className="event-card-main">
                <div className="row wrap">
                  <h3 style={{ margin: 0 }}>
                    <button className="linklike" onClick={() => go({ name: 'event', id: e.id })}>{e.title}</button>
                  </h3>
                  <span className={`badge ${mb.cls}`}>{mb.text}</span>
                  {e.status === 'cancelled'
                    ? <span className="badge red">已取消</span>
                    : <span className="badge green">报名开放</span>}
                  {e.can_checkin && <span className="badge blue">你是接待/主办</span>}
                </div>
                <div className="event-meta">
                  <span>📍 {e.location}</span>
                  <span>🕒 开始 {tp(e.start)}</span>
                  <span>✅ 报到截止 {tp(e.checkin_deadline)}</span>
                  <span>🚶 现场补位至 {tp(e.walkin_deadline)}</span>
                  {e.reconfirm_deadline && <span>🔁 再次确认截止 {tp(e.reconfirm_deadline)}</span>}
                </div>
                <div className="event-meta small-text muted">
                  资格：{e.eligibility_text}
                  {e.host ? `｜主办：${e.host.display_name}` : ''}
                </div>
                <div className="row wrap event-counts">
                  <span className="count-chip green">确定 {e.counts.confirmed + e.counts.change_pending}</span>
                  {e.counts.candidate > 0 && <span className="count-chip blue">候选 {e.counts.candidate}</span>}
                  <span className="count-chip amber">候补 {e.counts.waitlist}</span>
                  <span className="count-chip">已签到 {e.counts.checked_in}</span>
                  <span className="count-chip">席位 {e.counts.held}/{e.seats}</span>
                  {mine && rb && (
                    <span className={`badge ${rb.cls}`}>我的报名：{rb.text}</span>
                  )}
                </div>
                {mine?.invite?.status === 'offered' && (
                  <div className="notice success" style={{ margin: '8px 0 0' }}>
                    你有一个候补补位邀请待接受，到期 {mine.invite.expires.label}（剩 {mine.invite.remaining_minutes} 分钟逻辑时间）。
                    <button className="small primary" style={{ marginLeft: 8 }}
                      onClick={() => go({ name: 'event', id: e.id })}>去应答</button>
                  </div>
                )}
              </div>
              <div className="event-card-actions">
                <button className="primary" onClick={() => go({ name: 'event', id: e.id })}>
                  {mine ? '查看我的报名' : '查看 / 报名'}
                </button>
                {e.can_checkin && (
                  <button onClick={() => go({ name: 'event-checkin', id: e.id })}>接待签到台</button>
                )}
                {e.can_manage && (
                  <button className="warn" onClick={() => go({ name: 'event', id: e.id })}>主办管理</button>
                )}
              </div>
            </div>
          )
        })}
        {(events.data ?? []).length === 0 && !events.loading && (
          <div className="panel"><p className="muted">还没有活动，点击右上角“发布活动”创建第一个六座读书场。</p></div>
        )}
      </div>
    </div>
  )
}

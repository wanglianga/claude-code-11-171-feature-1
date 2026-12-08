import { useState } from 'react'
import { useAsync, useAuth, useRouter, useToast } from '../state'
import { endpoints } from '../api'
import type { EventItem, EventRegistration, EventStaffRow, EventExceptionRow, AuditEvent } from '../types'
import ClockPanel from '../components/ClockPanel'
import EventQr from '../components/EventQr'
import { modeBadge, regBadge, inviteBadge, tp, minuteToHHMM } from '../eventUi'

// ---------------- 报名/我的状态卡片 ----------------

function RegisterForm({ e, reload }: { e: EventItem; reload: () => void }) {
  const { user } = useAuth()
  const toast = useToast()
  const [phone, setPhone] = useState(user?.phone ?? '')
  const [busy, setBusy] = useState(false)
  const realName = user?.real_name || user?.display_name || user?.username

  const submit = async () => {
    setBusy(true)
    try {
      const reg = await endpoints.registerEvent(e.id, phone.trim() || undefined)
      toast(`报名已受理：${reg.status_text}`)
      reload()
    } catch (err) {
      toast((err as Error).message, 'err')
    } finally { setBusy(false) }
  }

  return (
    <div className="card register-form">
      <h3 style={{ marginTop: 0 }}>用本人资格报名</h3>
      <div className="notice info">
        本活动规则：{e.commitment_text}
        <br />资格要求：{e.eligibility_text}
      </div>
      <div className="grid2">
        <div>
          <label>报名姓名（取自你的账号实名，不可替他人填写）</label>
          <input value={realName ?? ''} disabled />
        </div>
        <div>
          <label>联系电话（仅提供给必要接待岗）</label>
          <input value={phone} onChange={(ev) => setPhone(ev.target.value)} placeholder="11 位手机号（可留空）" />
        </div>
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="primary" disabled={busy} onClick={() => void submit()}>
          {busy ? '提交中…' : '确认报名（我承诺用本人资格）'}
        </button>
        <span className="muted small-text">不公开完整人员名单；姓名与联系方式仅主办/在岗接待可见。</span>
      </div>
    </div>
  )
}

function MyRegistrationCard({ e, reg, reload }: { e: EventItem; reg: EventRegistration; reload: () => void }) {
  const toast = useToast()
  const { go } = useRouter()
  const rb = regBadge(reg.status)
  const inv = reg.invite
  const ib = inv ? inviteBadge(inv.status) : null
  const [busy, setBusy] = useState(false)

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true)
    try { await fn(); toast(ok); reload() }
    catch (err) { toast((err as Error).message, 'err') }
    finally { setBusy(false) }
  }

  const cancel = () => {
    const reason = window.prompt('退出报名（可选填写原因）。退出后释放的席位将按顺序递补候补。', '')
    if (reason === null) return
    void act(() => endpoints.cancelRegistration(reg.id, reason.trim() || undefined), '已退出报名，席位已释放并触发候补递补')
  }

  const reconfirm = () =>
    void act(() => endpoints.reconfirmRegistration(reg.id), '已按当前安排再次确认，确定席有效并签发新签到码')

  const acceptInvite = () =>
    void act(async () => {
      const r = await endpoints.acceptInvite(inv!.id)
      return r
    }, '候补接受成功：你已获得确定席')

  const declineInvite = () =>
    void act(() => endpoints.declineInvite(inv!.id), '已拒绝邀约，名额顺延下一位候补')

  return (
    <div className="card my-reg-card">
      <div className="row wrap">
        <h3 style={{ margin: 0 }}>我的报名状态</h3>
        <span className={`badge ${rb.cls}`}>{rb.text}</span>
        {reg.source === 'waitlist' && <span className="badge purple">候补补位转入</span>}
        {reg.source === 'walkin' && <span className="badge blue">现场补位</span>}
        <span className="spacer" />
        <span className="muted small-text">申请顺序 #{reg.apply_order}｜申请于 {tp(reg.applied)}</span>
      </div>

      {/* 状态时间线 */}
      <ul className="timeline">
        <li className="done">报名申请 · {tp(reg.applied)}</li>
        {reg.candidate_at && <li className={reg.status === 'candidate' ? 'current' : 'done'}>
          获得候选范围 · {tp(reg.candidate_at)}
        </li>}
        {reg.confirmed_at && <li className="done">
          获确定席 · {tp(reg.confirmed_at)}{reg.source === 'waitlist' ? '（候补接受）' : ''}
        </li>}
        {reg.status === 'change_pending' && <li className="current">活动变更，待按新安排重新确认</li>}
        {reg.checked_in_at && <li className="done">已签到入场 · {tp(reg.checked_in_at)}
          {reg.checkin?.staff ? `（接待 ${reg.checkin.staff.display_name}）` : ''}</li>}
        {reg.lapsed_at && <li className="lost">超时未回应，候选/保留已释放 · {tp(reg.lapsed_at)}</li>}
        {reg.cancelled_at && <li className="lost">报名终止 · {tp(reg.cancelled_at)}
          {reg.cancel_source === 'host' ? '（主办取消活动）' : '（本人退出）'}</li>}
        {reg.status === 'passed' && <li className="lost">候补邀约未应/拒绝，已顺延 · {inv?.responded ? tp(inv.responded) : ''}</li>}
        {reg.status === 'no_show' && <li className="lost">报到时限后未签到，记为未到场并释放席位</li>}
      </ul>

      {/* 候补邀约卡片 */}
      {inv && inv.status === 'offered' && (
        <div className={`invite-card ${inv.is_expired_now ? 'expired' : ''}`}>
          <div className="row wrap">
            <strong>🎟 候补补位邀请（{ib?.text}）</strong>
            <span className={`badge ${ib?.cls}`}>{ib?.text}</span>
            <span className="spacer" />
            <span className="small-text">到期 {inv.expires.label}（剩 {inv.remaining_minutes} 分钟逻辑时间）</span>
          </div>
          <p className="small-text" style={{ margin: '6px 0' }}>
            邀约按申请顺序逐个发放，到期时点即失效；同一席位不会同时承诺给多人。请在到期前接受。
          </p>
          <div className="row">
            <button className="primary" disabled={busy} onClick={acceptInvite}>接受补位，锁定席位</button>
            <button className="danger" disabled={busy} onClick={declineInvite}>拒绝（顺延下一位）</button>
          </div>
        </div>
      )}
      {inv && inv.status !== 'offered' && (
        <div className="row small-text muted">
          最近邀约：<span className={`badge ${ib?.cls}`}>{ib?.text}</span>
          {inv.expires?.label && <>到期时点 {inv.expires.label}；</>}
          {inv.responded?.label && <>应答于 {inv.responded.label}</>}
        </div>
      )}

      {/* 个人签到码 */}
      {reg.status === 'confirmed' && !reg.has_checkin && reg.checkin_qr_payload && (
        <div className="qr-section">
          <EventQr text={reg.checkin_qr_payload} size={172}
            caption={`我的个人签到码（第 ${reg.code_version} 版）· 请在报到时限前出示给接待岗`} />
          <div className="small-text muted">
            常规报到截止 {tp(e.checkin_deadline)}{reg.source === 'waitlist' ? `；候补补位签到宽限至 ${tp(e.walkin_deadline)}` : ''}。
            活动安排变更并重新确认后，本码会轮换，旧码立即失效。
          </div>
        </div>
      )}
      {reg.has_checkin && reg.checkin && (
        <div className="notice success">
          已完成签到：{reg.checkin.at.label}，办理接待 {reg.checkin.staff?.display_name ?? '—'}，
          方式：{reg.checkin.source === 'walkin' ? '现场补位' : reg.checkin.source === 'qr' ? '扫码' : '名册'}。
          该签到绑定你本人，不可重复使用或由他人冒用。
        </div>
      )}

      {/* 操作按钮 */}
      <div className="row" style={{ marginTop: 10 }}>
        {(reg.status === 'candidate') && (
          <button className="primary" disabled={busy} onClick={reconfirm}>
            再次确认出席（转确定席）
          </button>
        )}
        {reg.status === 'change_pending' && (
          <button className="warn" disabled={busy} onClick={reconfirm}>
            按变更后的安排重新确认（旧接受不自动生效）
          </button>
        )}
        {['waitlist', 'candidate', 'confirmed', 'change_pending'].includes(reg.status) && !reg.has_checkin && (
          <button className="danger" disabled={busy} onClick={cancel}>退出报名</button>
        )}
        {e.can_checkin && (
          <button onClick={() => go({ name: 'event-checkin', id: e.id })}>前往接待签到台 →</button>
        )}
      </div>
    </div>
  )
}

// ---------------- 主办管理面板 ----------------

function HostPanel({ e, reload }: { e: EventItem; reload: () => void }) {
  const toast = useToast()
  const staff = useAsync(() => endpoints.eventStaff(e.id), [e.id])
  const excs = useAsync(() => endpoints.eventExceptions(e.id), [e.id])
  const audits = useAsync(() => endpoints.eventAudit(e.id), [e.id])
  const [loc, setLoc] = useState(e.location)
  const [startDay, setStartDay] = useState(e.start.day ?? e.now.current_day)
  const [startMin, setStartMin] = useState(e.start.minute ?? 11 * 60)
  const [rules, setRules] = useState(e.rules_text)
  const [staffUser, setStaffUser] = useState('rec_lin')
  const [staffReason, setStaffReason] = useState('主办指定接待岗')
  const [excUser, setExcUser] = useState('proxy')
  const [excReason, setExcReason] = useState('')
  const [busy, setBusy] = useState(false)

  const act = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setBusy(true)
    try { await fn(); toast(ok); reload(); staff.reload(); excs.reload(); audits.reload(); after?.() }
    catch (err) { toast((err as Error).message, 'err') }
    finally { setBusy(false) }
  }

  const change = () => {
    const payload: Record<string, unknown> = {
      location: loc.trim(),
      start_day: startDay, start_minute: startMin,
      rules_text: rules,
    }
    void act(() => endpoints.changeEvent(e.id, payload),
      '变更已发布：已确定者转为待重新确认，旧二维码与接待台旧码失效并已通知')
  }

  const cancel = () => {
    const reason = window.prompt('取消活动原因（将通知全部报名/候补，且不制造缺席记录）：', e.cancel_reason ?? '')
    if (!reason || reason.trim().length < 2) { toast('取消原因至少 2 个字', 'err'); return }
    void act(() => endpoints.cancelEvent(e.id, reason.trim()), '活动已取消，通知已送达，签到事实保留')
  }

  const revoke = (s: EventStaffRow) => {
    const reason = window.prompt(`撤销 ${s.user.display_name} 的接待岗理由：`, '接待岗轮换/权限回收')
    if (!reason || reason.trim().length < 2) { toast('撤岗理由至少 2 个字', 'err'); return }
    void act(() => endpoints.revokeStaff(e.id, s.user.username, reason.trim()),
      `${s.user.display_name} 的接待权限已即时撤销`)
  }

  const grant = () =>
    void act(() => endpoints.grantStaff(e.id, staffUser.trim(), staffReason.trim() || undefined),
      `已授予 ${staffUser} 接待岗`)

  const addExc = () => {
    if (excReason.trim().length < 2) { toast('人工资格例外必须填写书面理由', 'err'); return }
    void act(() => endpoints.addException(e.id, excUser.trim(), excReason.trim()),
      `已为 ${excUser} 登记书面资格例外（不影响顺序与已确认者）`, () => setExcReason(''))
  }

  return (
    <div className="panel host-panel">
      <h2>主办管理</h2>
      <div className="notice info">
        你是本活动主办：可变更地点/主要时间、取消活动、授予/撤销接待岗、登记人工资格例外。
        主办<strong>不能</strong>直接插队或改动已确认者；资格例外只放行本人报名，不改变申请顺序。
      </div>

      <h3>变更地点 / 主要时间</h3>
      <div className="grid2">
        <div>
          <label>新地点</label>
          <input value={loc} onChange={(ev) => setLoc(ev.target.value)} />
          <label>新主要时间（开始）</label>
          <div className="row">
            第 <input type="number" min={0} className="w-day" value={startDay}
              onChange={(ev) => setStartDay(parseInt(ev.target.value || '0', 10))} /> 日
            <input className="w-time" value={minuteToHHMM(startMin)}
              onChange={(ev) => {
                const [h, m] = ev.target.value.split(':').map((x) => parseInt(x || '0', 10))
                if (!Number.isNaN(h) && !Number.isNaN(m)) setStartMin(h * 60 + m)
              }} />
          </div>
          <p className="small-text muted">保存主时间变更时，报到截止自动设为开始前 60 分钟、现场补位截止为前 30 分钟；若只改地点，时点不变。</p>
        </div>
        <div>
          <label>出席规则文本（可一并修订）</label>
          <textarea value={rules} onChange={(ev) => setRules(ev.target.value)} style={{ minHeight: 150 }} />
        </div>
      </div>
      <div className="row">
        <button className="warn" disabled={busy} onClick={change}>保存变更并触发已确定者重确认</button>
        <button className="danger" disabled={busy} onClick={cancel}>取消整个活动</button>
        <span className="small-text muted">当前日程版本 v{e.schedule_version}；变更后旧二维码立即作废。</span>
      </div>

      <h3>接待岗（撤权后旧页面操作即时 403）</h3>
      <table>
        <thead><tr><th>账号</th><th>姓名</th><th>状态</th><th>授权/撤销时间与理由</th><th>操作</th></tr></thead>
        <tbody>
          {(staff.data ?? []).map((s) => (
            <tr key={s.id}>
              <td className="mono">{s.user.username}</td>
              <td>{s.user.display_name}</td>
              <td><span className={`badge ${s.status === 'active' ? 'green' : 'red'}`}>
                {s.status === 'active' ? '在岗' : '已撤销'}</span></td>
              <td className="small-text">
                {s.granted?.label} 授权；{s.revoked?.label ? `｜${s.revoked.label} 撤销：${s.reason}` : `｜${s.reason ?? ''}`}
              </td>
              <td>{s.status === 'active'
                ? <button className="small danger" disabled={busy} onClick={() => revoke(s)}>撤岗</button>
                : <span className="muted small-text">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 8 }}>
        <input className="w-user" placeholder="接待账号，如 rec_lin" value={staffUser}
          onChange={(ev) => setStaffUser(ev.target.value)} />
        <input style={{ flex: 2 }} placeholder="授权理由（可选）" value={staffReason}
          onChange={(ev) => setStaffReason(ev.target.value)} />
        <button className="small primary" disabled={busy} onClick={grant}>授予接待岗</button>
      </div>

      <h3>人工资格例外（书面说明，仅放行本人）</h3>
      <table>
        <thead><tr><th>账号</th><th>姓名</th><th>例外理由</th><th>登记时间/主办</th></tr></thead>
        <tbody>
          {(excs.data ?? []).map((x: EventExceptionRow) => (
            <tr key={x.id}>
              <td className="mono">{x.user.username}</td><td>{x.user.display_name}</td>
              <td>{x.reason}</td><td className="small-text">{x.granted.label} / {x.granted_by.display_name}</td>
            </tr>
          ))}
          {(excs.data ?? []).length === 0 && <tr><td colSpan={4} className="muted">暂无例外</td></tr>}
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 8 }}>
        <input className="w-user" placeholder="账号，如 proxy" value={excUser}
          onChange={(ev) => setExcUser(ev.target.value)} />
        <input style={{ flex: 2 }} placeholder="书面理由（必填，至少 2 字）" value={excReason}
          onChange={(ev) => setExcReason(ev.target.value)} />
        <button className="small primary" disabled={busy} onClick={addExc}>登记资格例外</button>
      </div>

      <h3>活动审计（发布/报名/邀约/签到/变更/撤岗全部落痕）</h3>
      <div className="audit-mini">
        {(audits.data ?? []).slice(0, 30).map((a: AuditEvent) => (
          <div key={a.id} className="audit-line">
            <span className="muted small-text">第{a.day}日</span>
            <span className="mono">{a.action}</span>
            <span className="small-text">{a.actor?.display_name ?? '系统'}</span>
            {a.details && Object.keys(a.details).length > 0 && (
              <span className="muted small-text mono">{JSON.stringify(a.details)}</span>
            )}
          </div>
        ))}
        {(audits.data ?? []).length === 0 && <p className="muted small-text">暂无审计记录。</p>}
      </div>
    </div>
  )
}

// ---------------- 页面主体 ----------------

export default function EventDetailPage({ eventId }: { eventId: number }) {
  const { user } = useAuth()
  const { go } = useRouter()
  const e = useAsync(() => endpoints.event(eventId), [eventId])
  const reload = e.reload

  if (e.loading) return <div className="panel"><p className="muted">加载活动…</p></div>
  if (e.error || !e.data) return (
    <div className="panel">
      <div className="notice danger">加载失败：{e.error ?? '活动不存在'}</div>
      <button onClick={() => go({ name: 'events' })}>返回活动列表</button>
    </div>
  )
  const ev = e.data
  const mb = modeBadge(ev.commitment_mode)
  const cancelled = ev.status === 'cancelled'

  return (
    <div>
      <div className="panel">
        <div className="row">
          <button className="small" onClick={() => go({ name: 'events' })}>← 活动列表</button>
          <span className="spacer" />
          {ev.can_checkin && <button className="primary" onClick={() => go({ name: 'event-checkin', id: ev.id })}>
            接待签到台
          </button>}
        </div>
        <div className="row wrap" style={{ marginTop: 8 }}>
          <h2 style={{ margin: 0 }}>{ev.title}</h2>
          <span className={`badge ${mb.cls}`}>{mb.text}</span>
          {cancelled && <span className="badge red">活动已取消</span>}
          {ev.can_manage && <span className="badge blue">你是主办</span>}
          {ev.my_staff_role === 'reception' && <span className="badge blue">你是在岗接待</span>}
        </div>
        <p className="muted small-text" style={{ margin: '6px 0 0' }}>
          主办：{ev.host?.display_name}（@{ev.host?.username}）｜日程版本 v{ev.schedule_version}
          {cancelled && ev.cancel_reason ? `｜取消原因：${ev.cancel_reason}` : ''}
        </p>
        <div style={{ marginTop: 10 }}><ClockPanel clock={ev.now} onChanged={reload} compact /></div>
      </div>

      <div className="grid2 detail-grid">
        <div>
          <div className="panel">
            <h3>地点与时段（已获社区批准）</h3>
            <table className="info-table">
              <tbody>
                <tr><th>地点</th><td>{ev.location}</td></tr>
                <tr><th>活动开始</th><td>{tp(ev.start)}</td></tr>
                <tr><th>常规报到截止</th><td>{tp(ev.checkin_deadline)}</td></tr>
                <tr><th>现场补位截止</th><td>{tp(ev.walkin_deadline)}</td></tr>
                <tr><th>签到开放</th><td>{tp(ev.checkin_open)}</td></tr>
                {ev.reconfirm_deadline && <tr><th>再次确认截止</th><td>{tp(ev.reconfirm_deadline)}</td></tr>}
                {ev.signup_deadline && <tr><th>报名截止</th><td>{tp(ev.signup_deadline)}</td></tr>}
                <tr><th>候补邀约有效期</th><td>{ev.invite_ttl_minutes} 分钟（逐个发放、到期顺延）</td></tr>
                <tr><th>资格要求</th><td>{ev.eligibility_text}
                  {ev.eligibility_type === 'community' && ev.eligibility_community_name ? `（社区：${ev.eligibility_community_name}）` : ''}
                </td></tr>
                <tr><th>社区批准依据</th><td>{ev.approval_note}</td></tr>
              </tbody>
            </table>
            <h3>出席规则</h3>
            <div className="rules-box">{ev.rules_text}</div>
          </div>

          <div className="panel">
            <h3>名额承诺与实时占用</h3>
            <div className="seat-bar">
              <div className="seat-bar-fill" style={{ width: `${Math.min(100, (ev.counts.held / ev.seats) * 100)}%` }} />
            </div>
            <div className="row wrap event-counts">
              <span className="count-chip green">确定 {ev.counts.confirmed + ev.counts.change_pending}</span>
              {ev.counts.candidate > 0 && <span className="count-chip blue">候选 {ev.counts.candidate}</span>}
              <span className="count-chip amber">候补排队 {ev.counts.waitlist}</span>
              <span className="count-chip">已签到 {ev.counts.checked_in}/{ev.seats}</span>
              <span className="count-chip">剩余承诺席位 {ev.counts.remaining}</span>
            </div>
            <p className="muted small-text">
              计数口径：候选/确定/变更待确认均占承诺范围；超时未回应与报到超时分别结算为释放/未到场，
              <strong>未回答不会被自动记为出席</strong>。完整名单与联系方式仅接待岗可见。
            </p>
          </div>
        </div>

        <div>
          {cancelled ? (
            <div className="panel">
              <div className="notice danger">
                活动已由主办取消：报名与候补邀约终止，通知已送达；平台不制造全员缺席记录，已发生的签到事实保留。
              </div>
            </div>
          ) : ev.my_registration ? (
            <MyRegistrationCard key={ev.my_registration.id} e={ev} reg={ev.my_registration} reload={reload} />
          ) : ev.can_manage ? (
            <div className="panel">
              <div className="notice info">
                你是本活动主办（或平台管理员），主办账号无需报名自己发布的活动。
                可在下方「主办管理」变更安排、管理接待岗与资格例外，或进入「接待签到台」办理签到。
              </div>
              <div className="row">
                <button className="primary" onClick={() => go({ name: 'event-checkin', id: ev.id })}>前往接待签到台</button>
                <button onClick={() => document.querySelector('.host-panel')?.scrollIntoView({ behavior: 'smooth' })}>
                  打开主办管理
                </button>
              </div>
            </div>
          ) : (
            <RegisterForm e={ev} reload={reload} />
          )}

          {ev.can_manage && <HostPanel e={ev} reload={reload} />}
        </div>
      </div>
    </div>
  )
}

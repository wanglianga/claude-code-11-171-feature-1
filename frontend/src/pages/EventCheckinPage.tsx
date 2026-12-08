import { useState } from 'react'
import { useAsync, useRouter, useToast } from '../state'
import { endpoints } from '../api'
import type { EventRoster, EventRegistration } from '../types'
import EventQr from '../components/EventQr'
import ClockPanel from '../components/ClockPanel'
import { regBadge, tp } from '../eventUi'

export default function EventCheckinPage({ eventId }: { eventId: number }) {
  const { go } = useRouter()
  const toast = useToast()
  const roster = useAsync<EventRoster>(() => endpoints.roster(eventId), [eventId])
  const [code, setCode] = useState('')
  const [scanResult, setScanResult] = useState<string | null>(null)
  const [scanErr, setScanErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [walkUser, setWalkUser] = useState('walkin_wang')
  const [walkPhone, setWalkPhone] = useState('')

  const reload = () => roster.reload()
  const ev = roster.data?.event

  const doScan = async () => {
    if (!code.trim()) { setScanErr('请粘贴/扫描成员个人签到码'); return }
    setBusy(true); setScanErr(null); setScanResult(null)
    try {
      const r = await endpoints.eventCheckin(eventId, { code: code.trim() })
      const ci = r.checkin
      setScanResult(`签到成功：${ci.actual_user.display_name}（${ci.at.label}，${ci.source === 'walkin' ? '现场补位' : ci.source === 'qr' ? '扫码' : '名册'}）`)
      setCode('')
      toast('扫码签到成功')
      reload()
    } catch (e) {
      const msg = (e as Error).message
      setScanErr(msg)
      toast(msg, 'err')
    } finally { setBusy(false) }
  }

  const manualCheckin = async (r: EventRegistration) => {
    setBusy(true)
    try {
      const res = await endpoints.eventCheckin(eventId, { registration_id: r.id })
      toast(`已为 ${res.checkin.actual_user.display_name} 办理签到`)
      reload()
    } catch (e) {
      toast((e as Error).message, 'err')
    } finally { setBusy(false) }
  }

  const walkin = async () => {
    if (!walkUser.trim()) { toast('请填写现场补位成员的平台账号', 'err'); return }
    setBusy(true)
    try {
      await endpoints.walkin(eventId, walkUser.trim(), walkPhone.trim() || undefined)
      toast(`现场补位登记完成：${walkUser}`)
      setWalkPhone('')
      reload()
    } catch (e) {
      toast((e as Error).message, 'err')
    } finally { setBusy(false) }
  }

  const settle = async () => {
    try {
      await endpoints.settleEvent(eventId)
      toast('已按当前逻辑时钟结算到期事项')
      reload()
    } catch (e) { toast((e as Error).message, 'err') }
  }

  if (roster.loading) return <div className="panel"><p className="muted">加载接待台…</p></div>
  if (roster.error || !roster.data || !ev) {
    return (
      <div className="panel">
        <div className="notice danger">无法进入接待签到台：{roster.error ?? '加载失败'}（只有活动主办或在岗接待岗可访问；岗位被撤销后即时失权）</div>
        <div className="row">
          <button onClick={() => go({ name: 'events' })}>返回活动列表</button>
          <button onClick={() => go({ name: 'event', id: eventId })}>活动详情</button>
        </div>
      </div>
    )
  }

  const regs = roster.data.registrations
  const checked = regs.filter((r) => r.has_checkin)

  return (
    <div>
      <div className="panel">
        <div className="row">
          <button className="small" onClick={() => go({ name: 'event', id: eventId })}>← 活动详情</button>
          <span className="spacer" />
          <button className="small" onClick={() => void settle()}>推进结算到期事项</button>
        </div>
        <div className="row wrap" style={{ marginTop: 8 }}>
          <h2 style={{ margin: 0 }}>接待签到台 · {ev.title}</h2>
          <span className="badge green">已签到 {ev.counts.checked_in}</span>
          <span className="badge amber">待签到确定 {ev.counts.confirmed + ev.counts.change_pending - ev.counts.checked_in > 0
            ? ev.counts.confirmed + ev.counts.change_pending - ev.counts.checked_in : 0}</span>
        </div>
        <div style={{ marginTop: 10 }}><ClockPanel clock={ev.now} onChanged={reload} compact /></div>
      </div>

      <div className="grid2 desk-grid">
        <div>
          <div className="panel">
            <h3>扫码核验（成员个人签到码）</h3>
            <p className="muted small-text">
              成员在活动页出示个人二维码；把扫码枪/粘贴得到的载荷填入下方。旧活动版本二维码、
              变更前旧码、他人已用码都会被拒绝并给出原因。
            </p>
            <textarea className="scan-input" placeholder='粘贴二维码内容（JSON 或签到码令牌）'
              value={code} onChange={(e) => setCode(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void doScan() }} />
            <div className="row" style={{ marginTop: 8 }}>
              <button className="primary" disabled={busy} onClick={() => void doScan()}>核验并签到</button>
              <span className="muted small-text">Ctrl/Cmd+Enter 提交</span>
            </div>
            {scanResult && <div className="notice success" style={{ marginTop: 10 }}>{scanResult}</div>}
            {scanErr && <div className="notice danger" style={{ marginTop: 10 }}>{scanErr}</div>}

            <h3>本场接待台二维码（场次码）</h3>
            <div className="row" style={{ alignItems: 'flex-start', gap: 16 }}>
              {ev.desk_qr_payload && <EventQr text={ev.desk_qr_payload} size={150}
                caption="接待台场次码（改时间/地点后轮换，旧场次码失效）" />}
              <div className="small-text muted">
                <p>场次码用于核对当前场次与日程版本 v{ev.schedule_version}，<strong>不是</strong>个人签到码；</p>
                <p>个人签到以成员活动页的个人二维码或下方名册按钮为准，签到记录绑定实际到场人。</p>
              </div>
            </div>
          </div>

          <div className="panel">
            <h3>现场补位登记（窗口 {tp(ev.walkin_deadline)} 截止）</h3>
            <p className="muted small-text">
              仅限 {tp(ev.checkin_deadline)} 至 {tp(ev.walkin_deadline)}；补位人须是本平台本人账号且满足资格
              （无资格需主办先出具书面例外）。补位记录独立留存实际人与时刻，不顶替任何原报名签到。
            </p>
            <div className="row">
              <input className="w-user" placeholder="到场成员账号，如 walkin_wang" value={walkUser}
                onChange={(e) => setWalkUser(e.target.value)} />
              <input style={{ flex: 1 }} placeholder="联系电话（可选）" value={walkPhone}
                onChange={(e) => setWalkPhone(e.target.value)} />
              <button className="primary" disabled={busy} onClick={() => void walkin()}>补位登记并签到</button>
            </div>
          </div>
        </div>

        <div className="panel">
          <h3>接待名册（含姓名/联系方式，仅本岗可见）</h3>
          <div className="roster-scroll">
            <table className="roster-table">
              <thead>
                <tr><th>#</th><th>实际报名人</th><th>联系方式</th><th>状态</th><th>签到事实</th><th>操作</th></tr>
              </thead>
              <tbody>
                {regs.map((r) => {
                  const b = regBadge(r.status)
                  const canCheck = r.status === 'confirmed' && !r.has_checkin
                  return (
                    <tr key={r.id} className={r.has_checkin ? 'row-checked' : ''}>
                      <td>{r.apply_order}{r.source !== 'direct' && <div className="small-text muted">{r.source === 'waitlist' ? '候补' : '补位'}</div>}</td>
                      <td>
                        <strong>{r.contact_name ?? r.user.display_name}</strong>
                        <div className="small-text muted mono">@{r.user.username}</div>
                      </td>
                      <td className="mono small-text">{r.contact_phone ?? '—'}</td>
                      <td><span className={`badge ${b.cls}`}>{b.text}</span></td>
                      <td className="small-text">
                        {r.checkin ? (
                          <>
                            <span className="badge green">已签到</span>
                            <div>{r.checkin.at.label}</div>
                            <div className="muted">接待：{r.checkin.staff?.display_name ?? '—'}（{r.checkin.source}）</div>
                          </>
                        ) : <span className="muted">未签到</span>}
                      </td>
                      <td>
                        {r.has_checkin
                          ? <span className="small-text muted">不可重复/顶替</span>
                          : canCheck
                            ? <button className="small primary" disabled={busy} onClick={() => void manualCheckin(r)}>名册签到</button>
                            : <span className="small-text muted">—</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="muted small-text" style={{ marginBottom: 0 }}>
            共 {regs.length} 条报名记录，其中已签到 {checked.length} 人；真实到场数以签到事实为准，
            超时未签到由系统结算为未到场并释放席位。
          </p>
        </div>
      </div>
    </div>
  )
}

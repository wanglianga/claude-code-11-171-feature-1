import { useState } from 'react'
import { endpoints } from '../api'
import { useToast } from '../state'
import type { ClockState } from '../types'

/**
 * 可推进逻辑时钟（精确到分钟）。活动的再次确认截止、邀约到期、报到/补位截止
 * 都按这个时钟结算；推进后父页面应 reload 以刷新状态。
 */
export default function ClockPanel({ clock, onChanged, compact }: {
  clock: ClockState | null
  onChanged?: () => void
  compact?: boolean
}) {
  const toast = useToast()
  const [day, setDay] = useState<number>(clock?.current_day ?? 0)
  const [hm, setHm] = useState<string>(clock?.time ?? '09:00')
  const [busy, setBusy] = useState(false)

  const run = async (fn: () => Promise<ClockState>, okText: string) => {
    setBusy(true)
    try {
      const c = await fn()
      setDay(c.current_day)
      setHm(c.time)
      toast(okText.replace('{t}', c.label))
      onChanged?.()
    } catch (e) {
      toast((e as Error).message, 'err')
    } finally {
      setBusy(false)
    }
  }

  const setTime = () => {
    const [h, m] = hm.split(':').map((x) => parseInt(x, 10))
    if (Number.isNaN(day) || Number.isNaN(h) || Number.isNaN(m)) {
      toast('请输入合法的日与 HH:MM', 'err')
      return
    }
    void run(() => endpoints.clockSet(day, h * 60 + m), '逻辑时钟已设为 {t}，到期事项已结算')
  }

  return (
    <div className={`clock-panel ${compact ? 'compact' : ''}`}>
      <div className="clock-now">
        <span className="clock-dot" />
        <strong>逻辑时钟</strong>
        <span className="badge blue">{clock?.label ?? '加载中…'}</span>
      </div>
      <div className="row clock-actions">
        <button className="small" disabled={busy}
          onClick={() => void run(() => endpoints.clockAdvanceMinutes(10), '已推进 10 分钟 → {t}')}>
          +10 分钟
        </button>
        <button className="small" disabled={busy}
          onClick={() => void run(() => endpoints.clockAdvanceMinutes(60), '已推进 1 小时 → {t}')}>
          +1 小时
        </button>
        <button className="small" disabled={busy}
          onClick={() => void run(() => endpoints.advance(1).then(() => endpoints.clock()),
            '已推进 1 日 → {t}')}>
          +1 日
        </button>
        <span className="clock-set">
          设到 第 <input className="clock-day" type="number" min={0} value={day}
            onChange={(e) => setDay(parseInt(e.target.value || '0', 10))} /> 日
          <input className="clock-hm" value={hm} onChange={(e) => setHm(e.target.value)} placeholder="HH:MM" />
          <button className="small primary" disabled={busy} onClick={setTime}>设定并结算</button>
        </span>
      </div>
      {!compact && (
        <p className="muted small-text" style={{ margin: '6px 0 0' }}>
          所有截止/到期按此逻辑时钟判定；推进时钟会自动结算再次确认超时、报到超时与候补邀约到期，并按顺序递补。
        </p>
      )}
    </div>
  )
}

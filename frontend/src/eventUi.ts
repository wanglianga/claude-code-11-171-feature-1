import type { TimePoint } from './types'

export function regBadge(status: string): { text: string; cls: string } {
  const map: Record<string, { text: string; cls: string }> = {
    waitlist: { text: '候补中', cls: 'amber' },
    candidate: { text: '候选范围·待再次确认', cls: 'blue' },
    confirmed: { text: '已获确定席', cls: 'green' },
    change_pending: { text: '安排变更·待重新确认', cls: 'amber' },
    cancelled: { text: '已取消报名', cls: 'gray' },
    lapsed: { text: '超时未确认·已释放', cls: 'red' },
    passed: { text: '候补邀请未应·已顺延', cls: 'gray' },
    no_show: { text: '报到超时·未到场', cls: 'red' },
  }
  return map[status] ?? { text: status, cls: 'gray' }
}

export function inviteBadge(status: string): { text: string; cls: string } {
  const map: Record<string, { text: string; cls: string }> = {
    offered: { text: '邀约待接受', cls: 'amber' },
    accepted: { text: '邀约已接受', cls: 'green' },
    declined: { text: '已拒绝', cls: 'gray' },
    expired: { text: '邀约已到期', cls: 'red' },
    cancelled: { text: '邀约已取消', cls: 'gray' },
  }
  return map[status] ?? { text: status, cls: 'gray' }
}

export function modeBadge(mode: string): { text: string; cls: string } {
  return mode === 'firm'
    ? { text: '契约A · 报名即确定', cls: 'green' }
    : { text: '契约B · 再次确认', cls: 'purple' }
}

export function tp(t: TimePoint | null | undefined): string {
  return t?.label ?? '—'
}

/** 把 "第D日 HH:MM" 拆成表单所需的 day/minute；失败给默认值。 */
export function defaultSchedule(clockDay: number) {
  return {
    start_day: clockDay + 3,
    start_minute: 11 * 60,
    checkin_deadline_day: clockDay + 3,
    checkin_deadline_minute: 10 * 60,
    walkin_deadline_day: clockDay + 3,
    walkin_deadline_minute: 10 * 60 + 30,
    reconfirm_deadline_day: clockDay + 2,
    reconfirm_deadline_minute: 18 * 60,
    signup_deadline_day: clockDay + 2,
    signup_deadline_minute: 18 * 60,
    checkin_open_day: clockDay + 3,
    checkin_open_minute: 9 * 60,
  }
}

export function minuteToHHMM(m: number): string {
  return `${Math.floor(m / 60).toString().padStart(2, '0')}:${(m % 60).toString().padStart(2, '0')}`
}

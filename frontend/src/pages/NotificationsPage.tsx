import { useAsync, useAuth, useRouter, useToast } from '../state'
import { endpoints } from '../api'

export default function NotificationsPage() {
  const { user } = useAuth()
  const { go } = useRouter()
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => endpoints.notifications(), [user?.id])

  const open = async (n: { id: number; ref_type: string | null; ref_id: number | null; is_read: boolean }) => {
    if (!n.is_read) {
      try { await endpoints.markRead(n.id); reload() } catch (e) { toast((e as Error).message, 'err') }
    }
    if (n.ref_type === 'share' && n.ref_id) go({ name: 'share', id: n.ref_id })
    if (n.ref_type === 'event' && n.ref_id) go({ name: 'event', id: n.ref_id })
  }

  if (loading) return <p className="muted">加载中…</p>
  const unread = (data ?? []).filter((n) => !n.is_read).length
  return (
    <div className="panel">
      <div className="row">
        <h2 style={{ margin: 0 }}>我的通知</h2>
        <span className="badge amber">{unread} 条未读</span>
        <span className="spacer" />
        <button className="small" onClick={() => endpoints.markAllRead().then(() => { toast('已全部标读'); reload() })}>
          全部标读
        </button>
      </div>
      <div className="notice info">
        通知按人隔离，只可能来自你有权限的社区或你本人的内容；举报与跨区讨论不会通过通知泄露给无权限成员。
      </div>
      {(data ?? []).map((n) => (
        <div key={n.id} className="card" style={{ background: n.is_read ? '#fff' : '#f7fbfa' }}>
          <div className="row">
            {!n.is_read && <span className="unread-dot" />}
            <span className="badge gray">{n.type}</span>
            <span className="muted small-text">第{n.created_day}日</span>
          </div>
          <p style={{ margin: '6px 0' }}>{n.text}</p>
          {n.ref_type === 'share' && n.ref_id && (
            <button className="small" onClick={() => void open(n)}>打开相关分区帖</button>
          )}
          {n.ref_type === 'event' && n.ref_id && (
            <button className="small primary" onClick={() => void open(n)}>打开活动报名/签到页</button>
          )}
        </div>
      ))}
      {(data ?? []).length === 0 && <p className="muted">暂无通知。</p>}
    </div>
  )
}

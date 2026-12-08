import { useAsync, useAuth, useRouter, useToast, statusBadge } from '../state'
import { endpoints } from '../api'
import type { Community } from '../types'

export default function CommunitiesPage() {
  const { user } = useAuth()
  const { go } = useRouter()
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => endpoints.communities(), [user?.id])

  const apply = async (id: number) => {
    try {
      await endpoints.apply(id)
      toast('加入申请已提交，等待社区主/审核员批准')
      reload()
    } catch (e) { toast((e as Error).message, 'err') }
  }

  if (loading || !data) return <p className="muted">加载中…</p>

  return (
    <div className="panel">
      <h2>兴趣社区（共 {data.length} 个，含 1 个私密社区）</h2>
      <p className="muted small-text">
        成员资格逐社区独立：可读范围不会因为作者授权分享而扩大；私密社区非成员完全不可见内容。
      </p>
      {data.map((c: Community) => {
        const ms = c.my_membership
        const isMember = ms?.status === 'approved' || c.owner_id === user?.id
        return (
          <div key={c.id} className={`card ${c.is_private ? 'private' : ''}`}>
            <div className="row">
              <strong>{c.name}</strong>
              {c.is_private && <span className="badge purple">私密</span>}
              {ms && <span className={`badge ${statusBadge(ms.status).cls}`}>
                我的资格：{statusBadge(ms.status).text}{ms.role === 'moderator' ? '·审核员' : ''}
              </span>}
              {!ms && <span className="badge gray">未申请</span>}
            </div>
            <p className="muted">{c.description}</p>
            <div className="rules-box">本区明示规则：{c.rules}</div>
            {ms?.status === 'rejected' && (
              <p className="small-text" style={{ color: 'var(--danger)' }}>
                上次申请被拒（第{ms.decided_day}日）：{ms.decision_reason}
              </p>
            )}
            <div className="row" style={{ marginTop: 10 }}>
              <button className="primary" onClick={() => go({ name: 'community', id: c.id })}>
                进入社区
              </button>
              {!isMember && ms?.status !== 'pending' && (
                <button onClick={() => void apply(c.id)}>申请加入</button>
              )}
              {ms?.status === 'pending' && <span className="muted small-text">申请审批中…</span>}
            </div>
          </div>
        )
      })}
    </div>
  )
}

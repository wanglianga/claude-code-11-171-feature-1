import { useAsync, useAuth } from '../state'
import { endpoints } from '../api'

export default function AuditPage() {
  const { user } = useAuth()
  const { data, loading, error } = useAsync(() => endpoints.globalAudit(), [user?.id])
  if (!user?.is_platform_admin) {
    return <div className="panel"><div className="notice danger">只有平台管理员可查看全局审计。</div></div>
  }
  if (loading) return <p className="muted">加载中…</p>
  if (error) return <div className="panel"><div className="notice danger">{error}</div></div>
  return (
    <div className="panel">
      <h2>全局审计（平台管理员）</h2>
      <p className="muted small-text">
        汇总全部社区的申请、审批、拒批理由、撤回、撤岗、举报处置与待更正标记，保证作者承诺与审核理由可追查。
      </p>
      <table>
        <thead><tr><th>逻辑日</th><th>动作</th><th>操作者</th><th>社区ID</th><th>详情</th></tr></thead>
        <tbody>
          {(data ?? []).map((e) => (
            <tr key={e.id}>
              <td>第{e.day}日</td>
              <td className="mono">{e.action}</td>
              <td>{e.actor?.display_name ?? '系统'}</td>
              <td>{e.community_id ?? '—'}</td>
              <td className="small-text mono">{JSON.stringify(e.details)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

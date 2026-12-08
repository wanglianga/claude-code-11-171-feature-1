import { useRouter, statusBadge } from '../state'
import type { ShareView } from '../types'

// 社区内帖子列表：只展示当前读者有权看到的分享与可见模式
export default function ShareList({ shares, loading, error, onOpen, reload }: {
  shares: ShareView[]; loading: boolean; error: string | null;
  onOpen: (id: number) => void; reload: () => void
}) {
  const { go } = useRouter()
  if (loading) return <p className="muted">加载中…</p>
  if (error) return <div className="notice danger">{error}</div>
  if (shares.length === 0) return <p className="muted">本区还没有任何分享。</p>
  return (
    <>
      <p className="muted small-text">
        讨论与正文按社区隔离；即使同一共享稿，也不会把其他社区的讨论合并进来。
      </p>
      {shares.map((s) => (
        <div key={s.share_id} className="card">
          <div className="row">
            <a onClick={() => onOpen(s.share_id)}>
              {s.title ?? `分享 #${s.share_id}`}
            </a>
            <span className={`badge ${statusBadge(s.status).cls}`}>{statusBadge(s.status).text}</span>
            {s.display_mode === 'error_notice' && <span className="badge amber">待更正·错文停展</span>}
            {s.display_mode === 'readonly_snapshot' && <span className="badge blue">只读快照</span>}
            {s.community_is_private && <span className="badge purple">私密</span>}
          </div>
          <p className="small-text muted">
            本区已批版本：{s.own_approved_version ? `v${s.own_approved_version}` : '无'} ·
            对外当前承诺：{s.current_commit_version ? `v${s.current_commit_version}` : '无'} ·
            待审版本：{s.pending_version_no ? `v${s.pending_version_no}` : '无'}
          </p>
          {s.placeholder && <p className="small-text" style={{ color: 'var(--warn)' }}>{s.placeholder}</p>}
          {s.error_notice && (
            <div className="notice error-notice">
              第{s.error_notice.marked_day}日标记待更正：{s.error_notice.text}
              （当前展示版本 v{s.error_notice.shown_version_no}，修复版 v{s.error_notice.fix_version_no}）
            </div>
          )}
          <button className="small" onClick={() => go({ name: 'share', id: s.share_id })}>
            打开本区讨论
          </button>
        </div>
      ))}
    </>
  )
}

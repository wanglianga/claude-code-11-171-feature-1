import { useState } from 'react'
import { useToast, statusBadge } from '../state'
import { endpoints } from '../api'
import type { Community, ReviewItem } from '../types'

// 审核队列：展示不可变快照，强调“同刻核对实际文本”，拒批必须填理由
export default function ReviewQueue({ items, loading, community, reload }: {
  items: ReviewItem[]; loading: boolean; community: Community; reload: () => void
}) {
  const toast = useToast()
  const [openId, setOpenId] = useState<number | null>(null)

  const decide = async (it: ReviewItem, approve: boolean) => {
    let reason: string | undefined
    if (!approve) {
      reason = window.prompt('拒批版务理由（必填，将通知作者并留痕）') ?? ''
      if (!reason.trim()) { toast('拒批必须填写理由', 'err'); return }
    } else {
      reason = window.prompt('批准说明（可留空）') ?? undefined
    }
    try {
      await endpoints.reviewDecision(it.id, approve, reason)
      toast(approve ? '已批准（仅对本区该版本生效）' : '已拒批并通知作者')
      reload()
    } catch (e) { toast((e as Error).message, 'err') }
  }

  if (loading) return <p className="muted">加载中…</p>
  const pending = items.filter((i) => i.status === 'pending')

  return (
    <>
      <div className="notice info">
        审核以提交时冻结的文本快照为准；旧批准不会放行新文字。你不能审批本人提交的稿件；
        若审核员岗位被撤，本页操作会被后端拒绝。
      </div>
      <h3>待处理（{pending.length}）</h3>
      {pending.length === 0 && <p className="muted">当前没有待审项。</p>}
      {pending.map((it) => (
        <div key={it.id} className="card">
          <div className="row">
            <strong>《{it.snapshot_title}》v{it.version_no}</strong>
            <span className="badge amber">待审</span>
            <span className="muted small-text">
              作者 {it.author.display_name} · 第{it.submitted_day}日提交
            </span>
            {it.is_self_post && <span className="badge red">本人帖，须回避</span>}
          </div>
          {!it.snapshot_matches_version && (
            <div className="notice danger">快照与当前版本文本不一致，系统将阻止审批。</div>
          )}
          <div className="snapshot">{it.snapshot_body}</div>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="small" onClick={() => setOpenId(openId === it.id ? null : it.id)}>
              {openId === it.id ? '收起快照' : '核对快照全文'}
            </button>
            <button className="primary small" disabled={it.is_self_post}
              onClick={() => void decide(it, true)}>批准（仅本区）</button>
            <button className="danger small" disabled={it.is_self_post}
              onClick={() => void decide(it, false)}>拒批（填理由）</button>
          </div>
        </div>
      ))}

      <h3>历史审批记录</h3>
      <table>
        <thead><tr><th>版本</th><th>状态</th><th>决定日</th><th>审核员</th><th>理由</th></tr></thead>
        <tbody>
          {items.map((it) => (
            <tr key={it.id}>
              <td>v{it.version_no}</td>
              <td><span className={`badge ${statusBadge(it.status).cls}`}>{statusBadge(it.status).text}</span></td>
              <td>{it.decided_day ? `第${it.decided_day}日` : '—'}</td>
              <td>{it.decided_by?.display_name ?? '—'}</td>
              <td className="small-text">{it.reason ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small-text" style={{ marginTop: 8 }}>
        社区：{community.name}。所有决定日期取实际处理时的逻辑日，不预填更新时间。
      </p>
    </>
  )
}

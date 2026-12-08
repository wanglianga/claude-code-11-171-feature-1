import { useState } from 'react'
import { useToast, statusBadge } from '../state'
import { endpoints } from '../api'
import type { Report } from '../types'

// 举报版务：举报人/原因仅本区版务可见；审核员不办本人帖举报
export default function ReportList({ reports, loading, communityId, reload }: {
  reports: Report[]; loading: boolean;
  communityId: number; reload: () => void
}) {
  const toast = useToast()
  const [note, setNote] = useState<Record<number, string>>({})

  const resolve = async (rp: Report, outcome: 'resolved' | 'dismissed') => {
    const modNote = note[rp.id] ?? ''
    if (!modNote.trim()) { toast('处理举报必须填写版务说明', 'err'); return }
    try {
      await endpoints.resolveReport(rp.id, outcome, modNote)
      toast('举报已处理，举报人将收到通知')
      reload()
    } catch (e) { toast((e as Error).message, 'err') }
  }

  if (loading) return <p className="muted">加载中…</p>
  return (
    <>
      <div className="notice info">
        举报原因与举报人身份只对本社区必要版务公开，不会进入普通成员视图或跨社区通知。
        针对你本人内容的举报必须回避，交由其他审核员处理。
      </div>
      {reports.length === 0 && <p className="muted">暂无举报。</p>}
      {reports.map((rp) => (
        <div key={rp.id} className="card">
          <div className="row">
            <span className="badge blue">{rp.target_type} #{rp.target_id}</span>
            <span className={`badge ${statusBadge(rp.status).cls}`}>{statusBadge(rp.status).text}</span>
            <span className="muted small-text">第{rp.created_day}日举报</span>
          </div>
          <p><strong>举报原因：</strong>{rp.reason}</p>
          {rp.detail && <p className="small-text muted">补充：{rp.detail}</p>}
          <p className="small-text">举报人：{rp.reporter?.display_name}（@ {rp.reporter?.username}）</p>
          {rp.status === 'open' ? (
            <>
              <textarea placeholder="版务处理说明（必填，将回执给举报人）"
                value={note[rp.id] ?? ''}
                onChange={(e) => setNote((n) => ({ ...n, [rp.id]: e.target.value }))} />
              <div className="row" style={{ marginTop: 8 }}>
                <button className="primary small" onClick={() => void resolve(rp, 'resolved')}>
                  认定并处置
                </button>
                <button className="small" onClick={() => void resolve(rp, 'dismissed')}>驳回举报</button>
              </div>
            </>
          ) : (
            <p className="small-text">处理人：{rp.handled_by?.display_name ?? '—'}；
              第{rp.handled_day}日；说明：{rp.mod_note}</p>
          )}
        </div>
      ))}
    </>
  )
}

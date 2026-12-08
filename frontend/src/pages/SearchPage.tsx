import { useState } from 'react'
import { useRouter, useToast } from '../state'
import { endpoints } from '../api'
import type { SearchHit } from '../types'

export default function SearchPage() {
  const [keyword, setKeyword] = useState('')
  const [hits, setHits] = useState<SearchHit[] | null>(null)
  const [busy, setBusy] = useState(false)
  const { go } = useRouter()
  const toast = useToast()

  const run = async () => {
    if (!keyword.trim()) return
    setBusy(true)
    try {
      setHits(await endpoints.search(keyword.trim()))
    } catch (e) { toast((e as Error).message, 'err') } finally { setBusy(false) }
  }

  return (
    <div className="panel">
      <h2>全文搜索（严格按成员资格分区）</h2>
      <div className="notice info">
        只检索你当前有成员资格的社区；私密社区、待更正停展中的旧文、其他社区讨论都不会出现在结果里。
      </div>
      <div className="row">
        <input value={keyword} onChange={(e) => setKeyword(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && void run()} placeholder="输入关键词，例如 手作 / 夜跑 / 书单" />
        <button className="primary" disabled={busy} onClick={() => void run()}>
          {busy ? '检索中…' : '搜索'}
        </button>
      </div>
      {hits && (
        <div style={{ marginTop: 14 }}>
          <p className="muted small-text">命中 {hits.length} 条</p>
          {hits.map((h, i) => (
            <div key={i} className="card">
              <div className="row">
                <span className={`badge ${h.kind === 'post' ? 'green' : 'blue'}`}>
                  {h.kind === 'post' ? '帖子' : '回复'}
                </span>
                <strong>{h.title}</strong>
                <span className="muted small-text">{h.community_name}{h.version_no ? ` · v${h.version_no}` : ''}</span>
              </div>
              <p className="small-text" style={{ marginBottom: 6 }}>{h.snippet}</p>
              <button className="small" onClick={() => go({ name: 'share', id: h.share_id })}>
                打开所在分区帖
              </button>
            </div>
          ))}
          {hits.length === 0 && <p className="muted">没有命中内容（可能因为你没有相关社区权限）。</p>}
        </div>
      )}
    </div>
  )
}

import { useState } from 'react'
import { useAsync, useAuth, useRouter, useToast, statusBadge } from '../state'
import { endpoints } from '../api'
import type { PostDetail, Version } from '../types'
import NewPostForm from '../components/NewPostForm'

export default function MyPostsPage() {
  const { user } = useAuth()
  const { go } = useRouter()
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => endpoints.myPosts(), [user?.id])
  const [openId, setOpenId] = useState<number | null>(null)
  const [traceFor, setTraceFor] = useState<number | null>(null)

  if (loading) return <p className="muted">加载中…</p>
  return (
    <div className="panel">
      <h2>我的共享稿（作者承诺追踪）</h2>
      <div className="notice info">
        对外只有一个当前承诺：所有在区社区中最低的已批准版本。改稿只改这一份来源，
        但新正文须各社区都批准才共同替换；标记“旧内容有误”会立即在未批社区停展错文并挂待更正。
      </div>
      {(data ?? []).map((p) => (
        <div key={p.id} className="card">
          <div className="row">
            <strong>《{p.title}》</strong>
            <span className={`badge ${p.source_status === 'active' ? 'green' : 'gray'}`}>
              来源{statusBadge(p.source_status).text}
            </span>
            <span className="badge blue">最新版 v{p.latest_version_no}</span>
            <span className="badge amber">
              当前承诺 v{p.current_commit_version_no ?? '无'}
            </span>
            {p.error_notice_active && <span className="badge red">待更正生效中</span>}
          </div>
          <p className="small-text muted">
            创建于第{p.created_day}日
            {p.deleted_day ? `；来源第${p.deleted_day}日删除：${p.delete_reason}` : ''}
          </p>
          {p.error_notice_active && (
            <div className="notice error-notice">
              第{p.error_notice_day}日标记：{p.error_notice_text}（修复版 v{p.fix_version_no}）
            </div>
          )}

          <h3>各社区状态（逐区独立审批，讨论互不合并）</h3>
          <table>
            <thead><tr><th>社区</th><th>分享状态</th><th>本区已批</th><th>待审</th><th>操作</th></tr></thead>
            <tbody>
              {p.shares.map((s) => (
                <tr key={s.share_id}>
                  <td>{s.community_name}{s.community_is_private ? ' 🔒' : ''}</td>
                  <td><span className={`badge ${statusBadge(s.status).cls}`}>
                    {statusBadge(s.status).text}</span>
                    {s.status_note ? <div className="small-text muted">{s.status_note}</div> : null}
                  </td>
                  <td>{s.own_approved_version_no ? `v${s.own_approved_version_no}` : '—'}</td>
                  <td>{s.pending_version_no ? `v${s.pending_version_no}` : '—'}</td>
                  <td>
                    {s.can_view &&
                      <button className="small" onClick={() => go({ name: 'share', id: s.share_id })}>
                        打开本区页
                      </button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="row" style={{ marginTop: 10 }}>
            <button className="small" onClick={() => setOpenId(openId === p.id ? null : p.id)}>
              {openId === p.id ? '收起版本与操作' : '版本/改稿/分享/删除'}
            </button>
            <button className="small" onClick={() => setTraceFor(traceFor === p.id ? null : p.id)}>
              {traceFor === p.id ? '收起读取追查' : '成员读取追查'}
            </button>
          </div>

          {openId === p.id && (
            <div className="grid2" style={{ marginTop: 10 }}>
              <div>
                <h3>版本历史（不可变）</h3>
                {(p.versions ?? []).map((v: Version) => (
                  <div key={v.id} className="card">
                    <div className="row">
                      <strong>v{v.version_no}</strong>
                      <span className="muted small-text">第{v.created_day}日提交</span>
                      {v.supersedes_error && <span className="badge red">修复已确认错误</span>}
                    </div>
                    <div className="post-body" style={{ marginTop: 6 }}>{v.body}</div>
                    {v.author_note && <p className="small-text muted">作者备注：{v.author_note}</p>}
                  </div>
                ))}
              </div>
              <div>
                {p.source_status === 'active' && <RevisionForm post={p} onDone={reload} />}
                {p.source_status === 'active' && (
                  <div className="card">
                    <h3>分享到更多社区</h3>
                    <NewPostForm postId={p.id} onCreated={() => { reload(); toast('已提交新区审核') }} />
                  </div>
                )}
                {p.source_status === 'active' && <DeleteSource post={p} onDone={reload} />}
              </div>
            </div>
          )}

          {traceFor === p.id && <ReadTrace postId={p.id} />}
        </div>
      ))}
      {(data ?? []).length === 0 && <p className="muted">你还没有创建过共享稿，可从社区页发起。</p>}
    </div>
  )
}

function RevisionForm({ post, onDone }: { post: PostDetail; onDone: () => void }) {
  const latest = (post.versions ?? []).slice(-1)[0]
  const [title, setTitle] = useState(latest?.title ?? '')
  const [body, setBody] = useState(latest?.body ?? '')
  const [note, setNote] = useState('')
  const [fixError, setFixError] = useState(false)
  const [noticeText, setNoticeText] = useState('')
  const toast = useToast()

  const submit = async () => {
    if (!title.trim() || !body.trim()) { toast('标题与正文不能为空', 'err'); return }
    if (fixError && !noticeText.trim()) { toast('标记旧内容有误时必须填写待更正说明', 'err'); return }
    try {
      await endpoints.revision(post.id, {
        title, body, author_note: note || null,
        supersedes_error: fixError, error_notice_text: fixError ? noticeText : null,
      })
      toast('新版本已生成：各在区社区分别待审，全部批准前对外承诺不变')
      setNote(''); setNoticeText(''); setFixError(false)
      onDone()
    } catch (e) { toast((e as Error).message, 'err') }
  }

  return (
    <div className="card">
      <h3>提交修改（只改这一份来源）</h3>
      <label>标题</label>
      <input value={title} onChange={(e) => setTitle(e.target.value)} />
      <label>正文</label>
      <textarea value={body} onChange={(e) => setBody(e.target.value)} />
      <div className="small-text muted">字数：{body.length}（基线活动说明为 100 字）</div>
      <label>版本备注</label>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="例如：更正活动地址" />
      <label className="row" style={{ gap: 6 }}>
        <input type="checkbox" style={{ width: 'auto' }} checked={fixError}
          onChange={(e) => setFixError(e.target.checked)} />
        旧版本已确认有误（立即停展错文并发布待更正，不等审批）
      </label>
      {fixError && (
        <>
          <label>待更正说明（立即对未批社区展示）</label>
          <textarea value={noticeText} onChange={(e) => setNoticeText(e.target.value)}
            placeholder="例如：旧街十七号地址有误，正确为新园路八号，更正稿待批，暂勿前往旧地址。" />
        </>
      )}
      <div style={{ marginTop: 8 }}>
        <button className="primary small" onClick={() => void submit()}>生成新版本并送各区审核</button>
      </div>
    </div>
  )
}

function DeleteSource({ post, onDone }: { post: PostDetail; onDone: () => void }) {
  const toast = useToast()
  const del = async () => {
    const reason = window.prompt('删除来源共享稿的原因（各社区获准内容会保留为只读快照，不会静默删除）')
    if (!reason || !reason.trim()) return
    if (!window.confirm('确认删除来源？已获准的分区内容将标注“来源已删除”并保留。')) return
    try {
      await endpoints.deletePost(post.id, reason)
      toast('来源已删除，各社区快照与来源状态已更新')
      onDone()
    } catch (e) { toast((e as Error).message, 'err') }
  }
  return (
    <div className="card">
      <h3>删除来源共享稿</h3>
      <p className="small-text muted">
        不会删除其他社区已获准内容，也不会伪造未分享记录；各区改为只读快照并标明来源状态。
      </p>
      <button className="danger small" onClick={() => void del()}>删除来源稿</button>
    </div>
  )
}

function ReadTrace({ postId }: { postId: number }) {
  const { data, loading, error } = useAsync(
    () => endpoints.readTrace(postId), [postId])
  if (loading) return <p className="muted small-text">加载读取记录…</p>
  if (error) return <div className="notice danger">{error}</div>
  return (
    <table style={{ marginTop: 10 }}>
      <thead><tr><th>逻辑日</th><th>读者</th><th>社区</th><th>实际读到版本</th></tr></thead>
      <tbody>
        {(data ?? []).map((e, i) => (
          <tr key={i}>
            <td>第{e.day}日</td><td>{e.reader.display_name}</td>
            <td>{e.community_name}</td><td>v{e.version_no}</td>
          </tr>
        ))}
        {(data ?? []).length === 0 && <tr><td colSpan={4} className="muted">暂无普通成员读取记录</td></tr>}
      </tbody>
    </table>
  )
}

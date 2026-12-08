import { useState } from 'react'
import { useAsync, useAuth, useToast } from '../state'
import { endpoints } from '../api'
import type { Community } from '../types'

// 发帖/跨区分享：选择多个有权限的社区，一次生成一份共享稿、逐区待审
export default function NewPostForm({ defaultCommunityId, onCreated, postId }:
{ defaultCommunityId?: number; onCreated: (postId: number) => void; postId?: number }) {
  const { user } = useAuth()
  const toast = useToast()
  const communities = useAsync<Community[]>(() => endpoints.communities(), [user?.id])
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [note, setNote] = useState('')
  const [picked, setPicked] = useState<number[]>(defaultCommunityId ? [defaultCommunityId] : [])
  const [busy, setBusy] = useState(false)

  const eligible = (communities.data ?? []).filter(
    (c) => c.owner_id === user?.id || c.my_membership?.status === 'approved')

  const toggle = (id: number) =>
    setPicked((p) => p.includes(id) ? p.filter((x) => x !== id) : [...p, id])

  const submit = async () => {
    if (!title.trim() || !body.trim()) { toast('标题与正文不能为空', 'err'); return }
    if (picked.length === 0) { toast('至少选择一个你有成员资格的社区', 'err'); return }
    setBusy(true)
    try {
      if (postId) {
        // 已有共享稿：向新社区发起分享（仍须新区先审）
        for (const cid of picked) {
          await endpoints.shareExisting(postId, cid)
        }
        toast('已向所选社区发起分享，等待各区独立审批')
        onCreated(postId)
      } else {
        const r = await endpoints.createPost({
          title, body, community_ids: picked, author_note: note || null,
        })
        toast(`共享稿已创建，向 ${picked.length} 个社区分别提交待审`)
        onCreated(r.id)
      }
    } catch (e) { toast((e as Error).message, 'err') } finally { setBusy(false) }
  }

  return (
    <div>
      <h3>{postId ? '把该共享稿分享到更多社区' : '新建共享稿（一份正文，多区同稿、逐区审批）'}</h3>
      <div className="notice info">
        共享稿规则：作者只维护一份正文；每个所选社区各自审核、各自保留本区讨论。
        新版本须所有在区社区都批准后才共同替换，慢社区会拖住其他处；每区新文始终先审，批准不跨区通用。
      </div>
      {!postId && (
        <>
          <label>标题</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={256} />
          <label>正文</label>
          <textarea value={body} onChange={(e) => setBody(e.target.value)}
            placeholder="活动说明等正文内容" />
          <div className="small-text muted">字数：{body.length}</div>
          <label>作者备注（可选，仅随版本留痕）</label>
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </>
      )}
      {postId && (
        <p className="muted small-text">
          沿用该共享稿当前最新版本作为待审文本；新区仍须独立审批，不会沿用其他社区的批准。
        </p>
      )}
      <label>分享到的社区（仅列出你有资格的社区）</label>
      <div className="pill-list">
        {eligible.map((c) => (
          <button key={c.id} type="button"
            className={picked.includes(c.id) ? 'small primary' : 'small'}
            onClick={() => toggle(c.id)}>
            {c.name}{c.is_private ? '（私密）' : ''}
          </button>
        ))}
      </div>
      {eligible.length === 0 && <p className="muted small-text">你目前还没有任何已批准社区。</p>}
      <div style={{ marginTop: 14 }}>
        <button className="primary" disabled={busy} onClick={() => void submit()}>
          {busy ? '提交中…' : postId ? '发起跨区分享' : '提交各社区审核'}
        </button>
      </div>
    </div>
  )
}

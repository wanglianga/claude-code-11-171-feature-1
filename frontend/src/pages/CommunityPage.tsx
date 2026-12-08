import { useState } from 'react'
import { useAsync, useAuth, useRouter, useToast, statusBadge } from '../state'
import { endpoints } from '../api'
import type { Community, MemberRow, ReviewItem, Report, AuditEvent, ShareView } from '../types'
import NewPostForm from '../components/NewPostForm'
import ReviewQueue from '../components/ReviewQueue'
import ReportList from '../components/ReportList'
import ShareList from '../components/ShareList'

const TABS = ['shares', 'new-post', 'members', 'review', 'reports', 'audit'] as const
type Tab = (typeof TABS)[number]
const TAB_LABEL: Record<Tab, string> = {
  shares: '本区帖子', 'new-post': '发帖/跨区分享', members: '成员与申请',
  review: '审核队列', reports: '举报版务', audit: '本区审计',
}

export default function CommunityPage({ communityId, initialTab }:
{ communityId: number; initialTab: string }) {
  const { user } = useAuth()
  const { go } = useRouter()
  const toast = useToast()
  const [tab, setTab] = useState<Tab>((TABS.includes(initialTab as Tab) ? initialTab : 'shares') as Tab)

  const community = useAsync<Community>(() => endpoints.community(communityId), [communityId, user?.id])
  const members = useAsync<MemberRow[]>(() => endpoints.members(communityId), [communityId, user?.id, tab])
  const queue = useAsync<ReviewItem[]>(() => endpoints.reviewQueue(communityId), [communityId, tab])
  const reports = useAsync<Report[]>(() => endpoints.reports(communityId), [communityId, tab])
  const audit = useAsync<AuditEvent[]>(() => endpoints.communityAudit(communityId), [communityId, tab])
  const shares = useAsync<ShareView[]>(() => endpoints.communityShares(communityId), [communityId, tab])

  if (community.loading || !community.data) {
    if (community.error) return <div className="panel"><NoticeErr msg={community.error} /></div>
    return <p className="muted">加载中…</p>
  }
  const c = community.data
  const ms = c.my_membership
  const isMember = ms?.status === 'approved' || c.owner_id === user?.id
  const isMod = c.owner_id === user?.id || ms?.role === 'moderator'

  const guard = (fn: () => void) => {
    if (!isMember) { toast('你还不是本社区成员，请先申请加入并等待批准', 'err'); return }
    fn()
  }

  return (
    <div className="panel">
      <div className="row">
        <a onClick={() => go({ name: 'communities' })}>← 返回社区列表</a>
        <h2 style={{ margin: 0 }}>{c.name}</h2>
        {c.is_private && <span className="badge purple">私密社区</span>}
        {ms && <span className={`badge ${statusBadge(ms.status).cls}`}>
          {statusBadge(ms.status).text}{ms.role === 'moderator' ? '·审核员' : ''}
        </span>}
      </div>
      <p className="muted">{c.description}</p>
      <div className="rules-box">本区明示审核规则：{c.rules}</div>

      <div className="tabs">
        {TABS.map((t) => {
          const needMod = t === 'review' || t === 'reports' || t === 'audit'
          if (needMod && !isMod) return null
          return <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>
            {TAB_LABEL[t]}</button>
        })}
      </div>

      {tab === 'shares' && (
        <ShareList shares={shares.data ?? []} loading={shares.loading}
          error={shares.error} onOpen={(id) => go({ name: 'share', id })} reload={shares.reload} />
      )}

      {tab === 'new-post' && (
        isMember
          ? <NewPostForm defaultCommunityId={c.id} onCreated={(postId) => {
              toast('已提交各社区审核（每区新文始终先审，批准不跨区通用）')
              go({ name: 'my-posts' })
            }} />
          : <NoticeErr msg="只有本区成员可在本区发帖或分享。" />
      )}

      {tab === 'members' && (
        <MembersTab c={c} members={members.data ?? []} loading={members.loading}
          isMod={isMod} reload={() => { members.reload(); community.reload() }} />
      )}

      {tab === 'review' && isMod && (
        <ReviewQueue items={queue.data ?? []} loading={queue.loading}
          community={c} reload={() => { queue.reload(); shares.reload() }} />
      )}

      {tab === 'reports' && isMod && (
        <ReportList reports={reports.data ?? []} loading={reports.loading}
          communityId={c.id} reload={reports.reload} />
      )}

      {tab === 'audit' && isMod && (
        <AuditTab events={audit.data ?? []} loading={audit.loading} error={audit.error} />
      )}
    </div>
  )
}

function NoticeErr({ msg }: { msg: string }) {
  return <div className="notice danger">{msg}</div>
}

function MembersTab({ c, members, loading, isMod, reload }: {
  c: Community; members: MemberRow[]; loading: boolean; isMod: boolean; reload: () => void
}) {
  const toast = useToast()
  const [reason, setReason] = useState('')
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok); reload() } catch (e) { toast((e as Error).message, 'err') }
  }
  if (loading) return <p className="muted">加载中…</p>
  const pending = members.filter((m) => m.status === 'pending')
  return (
    <>
      {isMod && pending.length > 0 && (
        <>
          <h3>待处理加入申请（{pending.length}）</h3>
          {pending.map((m) => (
            <div key={m.membership_id} className="card">
              <div className="row">
                <strong>{m.user.display_name}</strong>
                <span className="muted small-text">@{m.user.username} · 第{m.applied_day}日申请</span>
              </div>
              <div className="row" style={{ marginTop: 8 }}>
                <button className="primary small"
                  onClick={() => void act(() => endpoints.decide(c.id, m.user.id, true, '符合加入条件'), '已批准加入')}>
                  批准
                </button>
                <button className="danger small"
                  onClick={() => {
                    const r = window.prompt('拒批理由（必填）')
                    if (r && r.trim()) void act(() => endpoints.decide(c.id, m.user.id, false, r), '已拒绝申请')
                  }}>拒批</button>
              </div>
            </div>
          ))}
        </>
      )}
      <h3>全部成员记录</h3>
      <table>
        <thead><tr><th>用户</th><th>状态</th><th>角色</th><th>决定日/理由</th><th>版务操作</th></tr></thead>
        <tbody>
          {members.map((m) => (
            <tr key={m.membership_id}>
              <td>{m.is_owner && '👑 '}{m.user.display_name} <span className="muted">@{m.user.username}</span></td>
              <td><span className={`badge ${statusBadge(m.status).cls}`}>{statusBadge(m.status).text}</span></td>
              <td>{m.is_owner ? '社区主' : m.role === 'moderator' ? '审核员' : '普通成员'}</td>
              <td className="small-text">{m.decided_day ? `第${m.decided_day}日` : '—'}
                {m.decision_reason ? `：${m.decision_reason}` : ''}</td>
              <td>
                {isMod && !m.is_owner && m.status === 'approved' && (
                  <div className="row">
                    {c.owner_id === m.user.id ? null : (
                      <>
                        <button className="small" onClick={() => void act(
                          () => endpoints.setModerator(c.id, m.user.id, m.role !== 'moderator'),
                          m.role === 'moderator' ? '已撤销审核员岗位（旧页面立即失效）' : '已设为审核员')}>
                          {m.role === 'moderator' ? '撤审核员' : '设审核员'}
                        </button>
                        <button className="danger small" onClick={() => {
                          const r = window.prompt('撤销该成员本区资格的理由（仅影响本社区）')
                          if (r && r.trim()) void act(
                            () => endpoints.removeMembership(c.id, m.user.id, r), '已撤销本区成员资格')
                        }}>撤资格</button>
                      </>
                    )}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small-text" style={{ marginTop: 10 }}>
        提示：撤资格只影响本社区，其在其他社区的资格与内容不变；本区其帖将停用并保留讨论占位。
      </p>
    </>
  )
}

function AuditTab({ events, loading, error }:
{ events: AuditEvent[]; loading: boolean; error: string | null }) {
  if (loading) return <p className="muted">加载中…</p>
  if (error) return <NoticeErr msg={error} />
  return (
    <table>
      <thead><tr><th>逻辑日</th><th>动作</th><th>操作者</th><th>详情</th></tr></thead>
      <tbody>
        {events.map((e) => (
          <tr key={e.id}>
            <td>第{e.day}日</td>
            <td className="mono">{e.action}</td>
            <td>{e.actor?.display_name ?? '系统'}</td>
            <td className="small-text mono">{JSON.stringify(e.details, null, 0)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

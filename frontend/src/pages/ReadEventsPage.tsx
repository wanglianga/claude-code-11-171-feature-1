import { useAsync, useAuth } from '../state'
import { endpoints } from '../api'

// 普通成员视角：我实际读到过哪些社区的哪些版本，用于更正影响追查
export default function ReadEventsPage() {
  const { user } = useAuth()
  const { data, loading } = useAsync(() => endpoints.readEvents(), [user?.id])
  if (loading) return <p className="muted">加载中…</p>
  return (
    <div className="panel">
      <h2>我的实际读取记录</h2>
      <div className="notice info">
        系统只在你作为普通成员打开分区帖时，记录你实际读到的分享版本与逻辑日；
        同一版本重复读取不重复登记。可据此判断某次更正发生前你是否读过旧版本。
      </div>
      <table>
        <thead><tr><th>逻辑日</th><th>社区</th><th>共享稿</th><th>读到的版本</th></tr></thead>
        <tbody>
          {(data ?? []).map((e) => (
            <tr key={e.id}>
              <td>第{e.day}日</td>
              <td>{e.community_name}</td>
              <td>《{e.post_title ?? '—'}》</td>
              <td>{e.version_no ? `v${e.version_no}` : '—'}</td>
            </tr>
          ))}
          {(data ?? []).length === 0 && <tr><td colSpan={4} className="muted">暂无读取记录</td></tr>}
        </tbody>
      </table>
    </div>
  )
}

"""HTTP 层冒烟测试：经 FastAPI 路由验证认证、权限码与序列化。

运行：cd backend && ../.venv/bin/python verify_http.py
"""
from fastapi.testclient import TestClient

from app.main import app
import seed_data

seed_data.build()
client = TestClient(app)
fails: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def login(username: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": "pass1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


h_alice = login("alice")
h_frank = login("frank")
h_henry = login("henry")
h_modjia = login("modjia")
h_modyi = login("modyi")

# 未登录被拒
check("未登录访问被 401 拦截", client.get("/api/communities").status_code == 401)
check("错误密码被 401 拦截",
      client.post("/api/auth/login", json={"username": "alice", "password": "bad"}).status_code == 401)

# 社区列表含明示规则与我的身份
comms = client.get("/api/communities", headers=h_alice).json()
check("社区列表返回 4 个社区", len(comms) == 4)
jia = next(c for c in comms if c["slug"] == "jia")
ding = next(c for c in comms if c["slug"] == "ding")
check("社区明示规则下发", "先审后公开" in jia["rules"])
check("丁区标记为私密", ding["is_private"] is True)

# 主帖三社区视图（按各社区成员身份读取）
for sid, hdr in ((1, h_frank), (2, h_modyi), (3, h_henry)):
    r = client.get(f"/api/shares/{sid}", headers=hdr)
    check(f"分享 {sid} 可读", r.status_code == 200 and r.json()["display_mode"] == "full")

# 非成员访问乙区被 403（henry 无乙区资格）
check("非乙区成员读乙区分享被 403", client.get("/api/shares/2", headers=h_henry).status_code == 403)

# 新发帖走完整 HTTP 流程：alice 在甲区发帖 → modjia 审批 → 成员可见
r = client.post("/api/posts", headers=h_alice, json={
    "title": "HTTP冒烟新活动", "body": "线上读书分享会，周三晚八点。", "community_ids": [jia["id"]]})
check("发帖成功并返回分享", r.status_code == 200 and len(r.json()["shares"]) == 1)
new_post_id = r.json()["id"]
q = client.get(f"/api/communities/{jia['id']}/review-queue", headers=h_modjia).json()
item = next(x for x in q if x["post_id"] == new_post_id and x["status"] == "pending")
r = client.post(f"/api/review-items/{item['id']}/decision", headers=h_modjia,
                json={"approve": True, "reason": "HTTP 审批通过"})
check("审批接口返回批准", r.status_code == 200 and r.json()["status"] == "approved")

# 审核员不能审批本人帖
r = client.post("/api/posts", headers=h_modjia, json={
    "title": "审核员本人帖", "body": "测试回避规则。", "community_ids": [jia["id"]]})
own_id = r.json()["id"]
q = client.get(f"/api/communities/{jia['id']}/review-queue", headers=h_modjia).json()
own_item = next(x for x in q if x["post_id"] == own_id and x["status"] == "pending")
r = client.post(f"/api/review-items/{own_item['id']}/decision", headers=h_modjia,
                json={"approve": True, "reason": "自审"})
check("自审被 400 拒绝", r.status_code == 400 and "本人" in r.json()["detail"])

# 回复与引用权限
r = client.post("/api/shares/1/replies", headers=h_frank, json={"body": "HTTP 甲区回复"})
check("成员可在本区回复", r.status_code == 200)
r = client.post("/api/shares/2/replies", headers=h_henry, json={"body": "越区回复"})
check("非成员跨区回复被 403", r.status_code == 403)

# 搜索分区隔离
r = client.post("/api/search", headers=h_frank, json={"keyword": "书单"})
check("甲区成员搜不到丁区私密书单", r.status_code == 200
      and all(x["community_name"] != "丁社区·私密读书会" for x in r.json()))

# 通知与逻辑日历
r = client.get("/api/notifications", headers=h_alice)
check("通知接口可用", r.status_code == 200 and isinstance(r.json(), list))
r = client.post("/api/calendar/advance", headers=h_alice, json={"days": 1})
check("逻辑日历推进", r.status_code == 200 and r.json()["current_day"] == 2)

# 举报版务：普通成员拿不到举报清单
r = client.get(f"/api/communities/{jia['id']}/reports", headers=h_frank)
check("举报清单仅版务可见", r.status_code == 403)

print("\n" + "=" * 50)
if fails:
    print(f"HTTP 冒烟失败 {len(fails)} 项：{fails}")
    raise SystemExit(1)
print("HTTP 冒烟全部通过。")

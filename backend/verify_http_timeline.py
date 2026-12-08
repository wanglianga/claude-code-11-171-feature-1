"""真实 HTTP 端口端到端时间线：待更正→甲丙先批被拖住→第3日乙批共同替换。

前置：uvicorn 已在 127.0.0.1:8000 运行且数据库为种子基线（第1日）。
运行：cd backend && ../.venv/bin/python verify_http_timeline.py
"""
import sys
import httpx

BASE = "http://127.0.0.1:8000/api"
client = httpx.Client(base_url=BASE, timeout=10)


def login(username: str) -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "pass1234"})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def main() -> int:
    alice = login("alice")
    h_jia, h_yi, h_bing = login("modjia"), login("modyi"), login("modbing")
    h_frank, h_gina, h_henry = login("frank"), login("gina"), login("henry")

    import seed_data

    def view(sid: int, h: dict) -> dict:
        return client.get(f"/shares/{sid}", headers=h).json()

    def pending(community_id: int, h: dict) -> dict:
        q = client.get(f"/communities/{community_id}/review-queue", headers=h).json()
        return next(i for i in q if i["post_id"] == 1 and i["status"] == "pending")

    # 第1日：三处均展示含错误地址的 v1
    for sid, h in ((1, h_frank), (2, h_gina), (3, h_henry)):
        body = view(sid, h)["body"]
        assert "旧街十七号" in body, f"分享{sid}基线应含旧地址"
    print("[OK] 第1日 三社区均公开同一 v1（旧街十七号，100字）")

    # 作者只改一份共享稿，声明旧地址确认有误
    r = client.post("/posts/1/revisions", headers=alice, json={
        "title": "周六手作聚会活动说明",
        "body": seed_data.EVENT_BODY_V2,
        "author_note": "更正地址",
        "supersedes_error": True,
        "error_notice_text": "旧街十七号地址有误，正确为新园路八号，更正稿待各社区审批，暂勿前往旧地址。",
    })
    r.raise_for_status()
    for sid, h in ((1, h_frank), (2, h_gina), (3, h_henry)):
        v = view(sid, h)
        assert v["display_mode"] == "error_notice" and v["body"] is None
        assert "新园路八号" in v["error_notice"]["text"]
    print("[OK] 标记后三处立即停展错文，只给待更正说明（不等审批）")

    comms = client.get("/communities", headers=alice).json()
    cid = {c["slug"]: c["id"] for c in comms}

    # 甲、丙当天批准；乙慢，不处理
    i_jia = pending(cid["jia"], h_jia)
    i_bing = pending(cid["bing"], h_bing)
    client.post(f"/review-items/{i_jia['id']}/decision", headers=h_jia,
                json={"approve": True, "reason": "甲区第1日批准"}).raise_for_status()
    client.post(f"/review-items/{i_bing['id']}/decision", headers=h_bing,
                json={"approve": True, "reason": "丙区第1日批准"}).raise_for_status()
    for sid, h in ((1, h_frank), (2, h_gina), (3, h_henry)):
        v = view(sid, h)
        assert v["display_mode"] == "error_notice", f"分享{sid}应仍在待更正"
        assert v["current_commit_version"] == 1, "慢社区乙未批，对外承诺必须停在 v1"
    print("[OK] 甲丙第1日已批 v2，但乙拖住：三处对外承诺仍为 v1 且继续待更正")

    # 逻辑日推进 2 天，乙批准（起始日不写死，避免与其他测试的顺序耦合）
    base_day = client.get("/calendar", headers=alice).json()["current_day"]
    day = client.post("/calendar/advance", headers=alice, json={"days": 2}).json()["current_day"]
    assert day == base_day + 2
    i_yi = pending(cid["yi"], h_yi)
    client.post(f"/review-items/{i_yi['id']}/decision", headers=h_yi,
                json={"approve": True, "reason": "乙区第3日批准"}).raise_for_status()
    for sid, h in ((1, h_frank), (2, h_gina), (3, h_henry)):
        v = view(sid, h)
        assert v["display_mode"] == "full"
        assert "新园路八号" in v["body"] and "旧街十七号" not in v["body"]
        assert v["approved_version"] == 2
    print("[OK] 第3日乙批准后，三处共同替换为新地址 v2，待更正解除")

    notes = client.get("/notifications", headers=alice).json()
    assert any("当前承诺" in n["text"] for n in notes), "应通知作者当前承诺变化"
    # D3 待更正已解除：现行帖正文均不含旧地址；命中旧地址的只可能是本区历史回复
    hits = client.post("/search", headers=h_frank, json={"keyword": "旧街十七号"}).json()
    assert all(h["kind"] != "post" for h in hits), "现行帖正文不得再含错误旧地址"
    assert all(h["community_name"] == "甲社区·手作邻里" for h in hits), "搜索不得跨社区泄露"
    # 乙区成员搜同一关键词：看不到甲区那条提到旧地址的回复
    yi_hits = client.post("/search", headers=h_gina, json={"keyword": "旧街十七号"}).json()
    assert all(h["community_name"] != "甲社区·手作邻里" for h in yi_hits)
    print("[OK] 通知与分区搜索行为正确，HTTP 时间线端到端全部通过")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except httpx.HTTPError as e:
        print(f"无法连接 {BASE}，请先启动 uvicorn 并播种：{e}", file=sys.stderr)
        raise SystemExit(2)

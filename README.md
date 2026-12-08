# 邻里兴趣社区：共享稿讨论 + 六席线下读书活动报名与到场办理

一个完整的全栈演示系统，包含两套相互独立、共用账号/通知/审计/逻辑日历的业务：

1. **兴趣社区共享稿**（0-1 基线能力，完整保留）：成员申请加入社区、社区主批准后发帖；
   值班审核员按本社区明示规则先审再公开；作者可修改/撤回；跨社区分享严格隔离讨论、回复、
   引用、搜索、通知与举报可见性。
2. **线下读书座位活动（本次交付）**：主办发布**已获社区批准**的地点、时段、资格、六个座位与
   出席规则；成员只能用本人资格报名；平台落实名额承诺契约、报名退出、候补按序补位（邀约带到期
   时点、逐个发放）、主办变更/取消、接待岗扫码/名册签到、现场补位与真实到场数，全部可追查。

- **前端**：React 18 + TypeScript + Vite（纯函数组件 + Hooks，无 UI 框架；二维码用 `qrcode` 生成真实可扫码）
- **后端**：FastAPI + SQLAlchemy 2 + Pydantic 2
- **持久化**：SQLite 单文件（命名卷持久化），零外部依赖；另提供 PostgreSQL/Redis 运行时但本项目不需要
- **时间**：可手动推进的**逻辑日历**（整数日 + 当日分钟），截止/到期按逻辑时刻判定，不依赖真实时钟
- **数据**：全部虚构账号、虚构内容；不接任何外部平台；不处理收费、座位优化或自动推荐

---

## 一、名额承诺协议（题目要求“由开发者确定一种”，本交付的落实方式）

题目给出两种合法契约。本系统的活动引擎把两条状态机都实现为**发布时二选一的事件级契约**，
但**每个活动只执行其中一种**，成员报名前在活动页与报名表中能看到所选规则：

| 契约 | 行为 | 种子中的复现场景 |
| --- | --- | --- |
| **B. 再次确认（平台默认/推荐，样例主线）** `reconfirm` | 合格报名先获**候选范围**；在约定时点前本人再次确认才转确定席；截止未回应即释放，系统随即按申请顺序邀约候补，候补早一日知道结果；已确定者多一次必需回应 | 活动 `id=1`《…（再次确认契约·样例主场）》，严格按题目第 0/2/3 日样例播种 |
| **A. 报名即确定** `firm` | 合格报名立即占确定名额、签发签到码，成员早知道有位、无需额外回应；未主动退出者保留到报到时限，过限未签到才结算释放，随后才邀约候补 | 活动 `id=2`《…（报名即确定契约·对照场）》，同一批 8 人、同一时间表 |

> 题目原文的两条样例时间线（第 0 日八人依序申请六座；1-4 第 2 日确认、5/6 无回应；
> 7/8 候补即时接受；第 3 日 11:00 开始、10:00 报到截止、10:30 现场补位截止）在
> `backend/verify_events.py` 的 B/C 两条线中用字面第 0/2/3 日锚点完整断言复现；
> 种子活动则把“样例第 0 日”锚定到全局逻辑第 1 日（见下“复现脚本”）。

### 关键不变量（均有自动化断言）

- 合格报名才占座；容量按 `候选/确定/变更待确认` 实时计数，分配在进程锁内并在锁内提交；
  **两人并发抢末席只可能一人得座**（`verify_events.py` E 线多线程断言）。
- 一个活动同一时刻至多一个 `offered` 候补邀约；一个候补未答，绝不向第二人承诺同一座；
  到期（接受时刻 == 到期时点即失效）或拒绝后才按 `apply_order` 顺延下一人。
- **不把未回答自动记出席**：再次确认超时 = `lapsed`（释放候选）；报到超时未签到 =
  `no_show`（结算事实并释放）；两者都有通知与审计。
- 签到事实一条报名至多一条，绑定**实际到场人 + 办理接待 + 逻辑时刻 + 方式**；
  同一码/同一记录重复使用或他人冒用返回 `already_checked_in`；已签到离场不可转让。
- 主办改**地点或主要时间**：`schedule_version+1`、轮换接待台二维码令牌；所有已确定者回到
  `change_pending` 并轮换个人签到码（旧二维码 `qr_stale` 409），须按新安排重新确认；
  原接受不默认同意新安排。
- 主办取消：终止全部未完成报名/邀约并逐个通知（含原因与“不记缺席”说明）；
  已发生的签到事实保留，不造全员缺席记录。
- 主办可对特定用户登记**书面人工资格例外**（只放行本人报名），但不能插队、不能改申请顺序、
  不能直接改动已确认者。
- 姓名/联系方式是报名快照，仅在**主办或在岗接待**的名册接口返回；普通成员的活动详情只含
  自己的联系方式，响应中不含他人手机号；完整名单不对成员公开。接待岗权限每次请求实时查库，
  撤权后旧页面的名册/签到操作立即 403。

---

## 二、一键启动（Docker，推荐交付方式）

```bash
cd /workspace/171-feature-1
docker compose up --build        # 首次构建并启动，浏览器打开 http://localhost:8000
```

- 多阶段 `Dockerfile`：Node 22 构建前端（`npm run build`）→ Python 3.12-slim 安装后端依赖并托管 `frontend/dist`。
- `docker-compose.yml`：端口 `8000`、命名卷 `app-data:/app/data`、健康检查 `/api/health`、`restart: unless-stopped`。
- 容器入口 `backend/entrypoint.sh`（LF 行尾，已通过 `sh -n`）：首启自动执行 `seed_data.py`
  （播种基线社区内容 + 全部活动样例账号/事件，逻辑日第 1 日 09:00）；数据库已存在则保留演示进度。
- 重置演示：`docker compose down -v && docker compose up --build`。
- FastAPI 自动交互文档：`http://localhost:8000/docs`（全栈项目，按任务约束不要求 Swagger 交付，但框架自带可用）。

> 诚实说明：本构建容器内**没有 `docker` 可执行文件**，因此未在此环境实际执行镜像构建；
> Dockerfile/compose/entrypoint 已按规范编写，入口脚本通过语法检查，全部应用行为已在本机
> Python 3.12 venv + 真实 uvicorn 端口上验证（见第六节）。

## 三、本地开发启动（无需 Docker）

运行时使用题目预装版本：Python `/opt/python-3.12/bin/python3`、Node `/opt/node-22/bin/node`、
npm `/opt/node-22/bin/npm`（pip 走清华源、npm 走 npmmirror，均已在环境配置）。

```bash
# 1) 后端 venv（仓库根目录，不复用其他环境）
cd /workspace/171-feature-1
/opt/python-3.12/bin/python3 -m venv .venv
.venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r backend/requirements.txt

# 2) 播种（重建 backend/data/app.db：基线共享稿场景 + 活动样例）
cd backend
../.venv/bin/python seed_data.py

# 3) 启动 API + 托管已构建前端（端口 8000）
STATIC_DIR=../frontend/dist ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

前端热更新开发（另开终端）：

```bash
cd /workspace/171-feature-1/frontend
/opt/node-22/bin/npm install --registry=https://registry.npmmirror.com
/opt/node-22/bin/npm run dev     # http://localhost:5173 ，/api 代理到 127.0.0.1:8000
```

生产构建：`cd frontend && npm run build`（`tsc -b && vite build`，零类型错误，产物在 `frontend/dist`）。

---

## 四、测试账号（全部虚构，密码统一 `pass1234`）

### 活动场景账号（本次新增）

| 账号 | 身份 | 用途 |
| --- | --- | --- |
| `bookhost` | 沈砚，读书座位活动主办 | 发布/变更/取消活动、授撤接待岗、登记资格例外、看审计 |
| `ev1`…`ev8` | 读者1·林一 … 读者8·周八 | 样例八人依序申请；`ev1-6` 为首批范围，`ev7/ev8` 候补 1/2 位；均持 `reading_club` 资格 |
| `rec_lin` | 林小夏，活动接待岗（种子中在岗） | 名册、扫码/手动签到、现场补位；可被主办实时撤权 |
| `rec_chen` | 陈接待（种子中**已撤销**接待岗） | 验证撤权后名册/签到立即 403 |
| `proxy` | 吴代，**无读书资格** | “未资格者代报名”被 403；主办可对其登记书面例外后放行 |
| `walkin_wang` | 王现场，有资格 | 现场补位演示 |
| `race_a` / `race_b` | 抢座甲/乙，有资格 | 抢末席并发演示（事件 3 已预置 5 个占座人 `race_h1..h5`） |

### 基线社区账号（保留）

`admin`（平台管理员）、`alice`（林安安，共享稿作者，甲乙丙成员）、
`modjia/modyi/modbing/modding`（四社区主兼审核员）、`karen`（甲区审核员）、`ella`（乙区审核员）、
`frank`（甲+乙）、`gina`（乙）、`henry`（丙）、`ivan`（甲+丁私密）、`dana`（丁）。

种子事件一览（`GET /api/events`）：

| id | 事件 | 契约 | 种子时刻状态（逻辑时钟第 1 日 09:00） |
| --- | --- | --- | --- |
| 1 | 六席线下读书座位·共读会（**再次确认·样例主场**） | `reconfirm` | ev1-6 候选；ev7/8 候补；rec_lin 在岗、rec_chen 已撤 |
| 2 | 六席线下读书座位·共读会（**报名即确定·对照场**） | `firm` | ev1-6 已确定并签发码；ev7/8 候补 |
| 3 | 末席抢报测试场 | `firm` | 5 席已占，剩 1 席给 race_a/race_b |
| 4 | 现场补位演示场 | `firm` | ev1-6 已确定未签到，用于 10:00 后补位演示 |

事件 1/2 的时间表（全局逻辑日，样例相对日 +1 锚定）：申请=第1日 09:00（样例第0日）；
再次确认截止=**第3日 18:00**（样例第2日）；报到截止=**第4日 10:00**；现场补位截止=**第4日 10:30**；
开始=**第4日 11:00**（样例第3日）；候补邀约有效期 60 分钟。

---

## 五、页面与演示路径

顶部导航新增 **「读书座位活动」**，共五个交付页面/区域：

1. **活动发布**：`/` → 读书座位活动 →「＋ 发布活动（主办）」。表单含标题、社区批准依据、
   地点、资格类型（资格标签/指定社区成员/开放）、契约二选一卡片、座位数、全部关键时点
   （开始/报到截止/补位截止/再次确认截止/报名截止/签到开放）、邀约时长、出席规则。
2. **个人报名状态**：活动详情页右侧「我的报名状态」：报名表单（姓名取自账号实名、电话仅接待可见）、
   状态时间线（申请→候选→确认/变更待确认→签到/释放）、再次确认按钮、退出按钮、个人签到二维码。
3. **候补邀约**：详情页邀约卡片（到期时点 + 剩余逻辑分钟 + 接受/拒绝）；导航栏「通知」可点进对应活动；
   活动列表卡片对在途邀约显示提醒。
4. **接待签到**：详情页/列表「接待签到台」：粘贴或扫码枪录入个人二维码核验（成功显示实际人/时刻，
   旧码/已用码/错码给出明确原因）、本场接待台二维码（改期轮换）、名册表（姓名电话/状态/签到事实/
   逐人签到按钮）、现场补位登记（账号 + 电话，窗口与资格后端校验）。
5. **主办变更**：详情页「主办管理」：改地点/主时间/规则（保存即触发已确定者重确认 + 旧码失效 +
   全员通知）、取消活动（必填原因）、接待岗授予/撤权（含理由与实时权限）、人工资格例外登记、
   活动审计流（`event.publish/register/reconfirm/invite_*/checkin/walkin/change/cancel/staff_*/...`）。

顶栏与活动页均有**逻辑时钟面板**：`+10 分钟 / +1 小时 / +1 日 / 设定到 第D日 HH:MM 并结算`。

### 推荐手工复现：样例主线（活动 id=1，再次确认契约）

1. `ev1` 登录 → 读书座位活动 → 打开「…再次确认契约·样例主场」，可见 6 候选 + 2 候补。
2. 时钟设到 **第3日 12:00**；分别登录 `ev1/ev2/ev3/ev4` 在详情页点「再次确认出席」
   （恰 4 次额外回应，审计 `event.reconfirm` 可查）；`ev5/ev6` 不操作。
3. 时钟设到 **第3日 18:01**（越过截止）：页面自动结算 → ev5/ev6「超时未确认·已释放」；
   `ev7` 收到邀约（到期 19:01）。
4. 登录 `ev7` → 邀约卡片「接受补位」→ 转确定席并出现个人二维码；系统随即向 `ev8` 发邀约；
   登录 `ev8` 接受。最终确定席 = ev1-4 + ev7 + ev8，恰好 6 席。
5. 时钟设到 **第4日 09:30**；登录 `rec_lin` → 接待签到台 → 在名册为 ev1-4 点「名册签到」。
6. 时钟设到 **第4日 10:10**：用 `ev7` 详情页的个人二维码在签到台扫码（或名册按钮）签到；
   **10:20** 为 ev8 签到（候补补位宽限到 10:30）。名册显示真实到场 6 人。
7. 用 `ev5` 尝试签到 → 后端拒绝（已释放，不能挤掉已接受补位者）；重复扫 ev7 的码 →
   `already_checked_in` 并显示原签到人与时刻。

### 题目指定的六个演示点

- **两人抢末席**：活动 3 仅剩 1 席；用 `race_a`、`race_b` 两个浏览器会话同时点报名
  （自动化见 `verify_events.py` E 线多线程）：一人 `confirmed`、一人 `waitlist`，计数不超卖。
- **未资格者代报名**：`proxy` 打开活动 1 点报名 → 403 `not_eligible`（“只能用本人资格报名…”）；
  主办 `bookhost` 在活动某场的「人工资格例外」为 proxy 填书面理由后，proxy 本人即可报名（仍按顺序排队）。
- **候补接受与邀请到期同刻**：`verify_events.py` D 线把时钟/时刻精确设到 `expires_min` 调用接受 →
  409 `invitation_expired`，邀约置 expired、队首转 passed，并只向次位发下一个邀约；
  UI 上可用发布表单建短 TTL 活动 + 时钟设定到到期分钟复现。
- **接待岗撤权**：种子 `rec_chen` 已撤（其访问名册/签到直接 403）；用 `bookhost` 在活动 1
  主办管理对 `rec_lin` 点「撤岗」并填理由 → `rec_lin` 刷新后名册与签到均 403。
- **改时间后旧二维码**：在任一已有确定者的活动上，`bookhost` 保存新地点/新开始时间
  （如第 9 日 14:00）→ 版本 v2、确定者变 `change_pending`、旧个人码/接待台码作废；
  接待扫旧码得 409 `qr_stale`；成员重新确认后新码签到成功（`verify_events.py` F 线与 HTTP 段自动化）。
- **一致性总检**：活动详情计数、名册、通知中心、成员自己的状态页、`/api/events/{id}/audit`
  与 `audit_events` 表中的承诺/邀约/签到/变更记录完全对应；取消活动后只见终止通知，无 `no_show` 批量记录。

> 另一条「报名即确定」样例线（活动 2）的手工要点：ev1-6 第 1 日即有确定席与码；
> ev1-4 在第 4 日 09:50 签到；时钟推进到第 4 日 10:01 后 ev5/6 才结算 `no_show` 并向 ev7 发邀约，
> ev7/ev8 接受后于 10:30 前签到——全程不会提前删除 5/6。完整断言见验证脚本 C 线。

---

## 六、验证方式与本次实际验证结论

以下命令均在本交付容器内**实际执行**（Python 解释器 `/workspace/171-feature-1/.venv/bin/python`，
由 `/opt/python-3.12/bin/python3 -m venv` 创建并按清华源安装依赖）：

| 验证 | 命令（`backend/` 目录） | 实际结果 |
| --- | --- | --- |
| 活动领域规则 + HTTP 端到端（82 个断言：两条样例时间线、抢座并发、代报名、到期同刻、撤权、旧码、取消、补位、隐私） | `../.venv/bin/python verify_events.py` | **82/82 通过，退出码 0** |
| 基线共享稿领域场景回归（A–P 全部场景） | `../.venv/bin/python verify_scenarios.py` | **55/55 通过** |
| 基线 HTTP 路由/认证/权限冒烟 | `../.venv/bin/python verify_http.py` | **全部通过** |
| 真实 uvicorn 端口主时间线回归（待更正→拖住→共同替换） | 先启动 `uvicorn app.main:app --port 8000`（`STATIC_DIR=../frontend/dist`），再 `../.venv/bin/python verify_http_timeline.py` | **5 个检查点全部 OK，退出码 0** |
| 前端类型检查 + 生产构建 | `cd frontend && /opt/node-22/bin/npm run build` | **`tsc -b` 零错误，vite 构建成功**（JS 245.14 kB / gzip 81.97 kB，CSS 10.09 kB） |
| 真实服务器静态托管与 API 冒烟 | `curl /api/health`、`curl /`（SPA index）、`curl /assets/index-*.js`（200）、bookhost 登录、`GET /api/events` | 全部符合预期；4 个种子事件状态正确 |
| 容器入口语法/行尾 | `sh -n backend/entrypoint.sh` | **OK**（已统一为 LF，避免 CRLF 导致 dash 无法解析 `then`） |

`verify_events.py` 每次运行先 `seed_data.build()` 重建库，再用独立会话与 `TestClient` 断言，
覆盖服务层与 HTTP 层（含全局 `DomainError`→HTTP 状态码映射）。验证后已重新执行
`seed_data.py`，工作区 `backend/data/app.db` 为干净的第 1 日种子基线（该目录在 `.gitignore` 中，
Docker 首启也会自动播种）。

关键可追查能力：所有报名/确认/邀约/应答/到期/签到/补位/授撤岗/例外/变更/取消都写
`audit_events`（新增 `event_id` 关联，活动主办可在「活动审计」或 `GET /api/events/{id}/audit` 查看，
平台管理员另有全局审计页）；每步同时产生按人隔离的 `notifications`，通知可深链回活动页。

## 七、API 概览（前缀 `/api`，除登录/健康外均需 `Authorization: Bearer <token>`）

- 时钟：`GET /clock`、`POST /clock/set`、`POST /clock/advance-minutes`（既有 `POST /calendar/advance` 同步结算活动）
- 活动：`GET /events`、`POST /events`、`GET /events/{id}`（自动结算到期）、`POST /events/{id}/settle`
- 报名：`POST /events/{id}/register`、`POST /event-registrations/{rid}/cancel`、`POST /event-registrations/{rid}/reconfirm`
- 候补：`POST /event-invites/{iid}/accept`、`POST /event-invites/{iid}/decline`
- 接待：`GET /events/{id}/roster`、`POST /events/{id}/checkin`（`{code}` 或 `{registration_id}`）、`POST /events/{id}/walkin`
- 主办：`GET/POST /events/{id}/staff`、`POST /events/{id}/staff/revoke`、
  `GET/POST /events/{id}/exceptions`、`POST /events/{id}/change`、`POST /events/{id}/cancel`、`GET /events/{id}/audit`
- 基线：`/auth/*`、`/communities/*`、`/posts/*`、`/shares/*`、`/review-items/*`、`/reports/*`、
  `/search`、`/notifications/*`、`/read-events`、`/audit`、`/health`

## 八、目录结构（新增/改动）

```
.
├── Dockerfile / docker-compose.yml     # 多阶段构建 + 一键启动（已规范化 LF）
├── README.md
├── backend/
│   ├── requirements.txt               # fastapi/uvicorn/sqlalchemy/pydantic/httpx（无新增后端依赖）
│   ├── entrypoint.sh                   # 首启播种 + uvicorn（LF，sh -n 通过）
│   ├── seed_data.py                    # 基线数据 + 活动样例（4 事件/20+ 活动账号/资格标签/岗位/例外）
│   ├── verify_events.py                # 【新】活动 82 项断言（领域 + HTTP）
│   ├── verify_scenarios.py             # 基线 55 项（回归）
│   ├── verify_http.py / verify_http_timeline.py
│   └── app/
│       ├── main.py                     # 路由注册 + DomainError 统一映射 + SPA 托管
│       ├── models.py                   # 新增 Event/Registration/Invite/Staff/Exception/CheckIn/UserQualification；
│       │                               # AppState 增 clock_minute；User 增 real_name/phone；AuditEvent 增 event_id
│       ├── database.py                 # SQLite busy_timeout + PRAGMA（并发写兜底）
│       ├── events_service.py           # 【新】时钟/契约状态机/抢座锁/候补队列/签到/变更/取消/权限
│       ├── event_schemas.py            # 【新】活动 Pydantic 模型
│       ├── event_serializers.py         # 【新】权限收敛序列化（联系方式仅接待岗）
│       ├── routers/events.py           # 【新】全部活动 API
│       └── services.py / serializers.py / routers/*  # 基线能力（audit 助手兼容 event_id）
└── frontend/
    ├── package.json                    # 新增 qrcode + @types/qrcode
    └── src/
        ├── App.tsx / state.tsx / api.ts / types.ts   # 路由、导航、接口、类型接入活动模块
        ├── eventUi.ts                  # 【新】状态徽章/时间格式化/日程默认值
        ├── components/EventQr.tsx      # 【新】真实二维码
        ├── components/ClockPanel.tsx   # 【新】可推进逻辑时钟
        └── pages/EventsPage.tsx        # 【新】活动大厅 + 发布
        └── pages/EventDetailPage.tsx   # 【新】报名状态/候补邀约/个人码/主办管理
        └── pages/EventCheckinPage.tsx  # 【新】接待签到台/名册/现场补位
        └── styles.css                 # 追加活动模块样式
```

## 九、边界与隐私

- 免费活动，不接入支付；不做座位优化、不做自动推荐、不做真实短信/邮件。
- 逻辑时钟是演示推进器（任何登录成员都可推进，与基线“顶栏推进日历”一致）；所有截止判定只认逻辑时刻。
- 报名姓名/电话为虚构数据下的演示快照，仅主办与在岗接待可在名册看到；二维码载荷含一次性签到令牌与
  版本号，活动变更即轮换失效；令牌为不透明随机串（`secrets.token_urlsafe`）。
- 社区基线的严格分区隔离、审核回避、快照不可变等约束在本次改动后全部回归通过（55/55 + HTTP 冒烟 + 真实端口时间线）。

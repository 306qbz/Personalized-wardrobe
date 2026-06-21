# 个性化衣橱 (Personalized Wardrobe)

> 一个让用户录入自己的衣物、组合并复用搭配、标记穿着历史,并基于衣橱 + 天气 + 场合 + 历史主动推荐今日穿搭的移动端 Web App。

[![Status](https://img.shields.io/badge/status-MVP-blue)]()
[![Stack](https://img.shields.io/badge/stack-Vue%203%20%7C%20FastAPI%20%7C%20SQLite-green)]()
[![License](https://img.shields.io/badge/license-TBD-lightgrey)]()

---

## 目录

- [项目背景](#项目背景)
- [核心特性](#核心特性)
- [用户故事覆盖](#用户故事覆盖)
- [技术栈](#技术栈)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
  - [环境要求](#环境要求)
  - [后端启动](#后端启动)
  - [前端启动](#前端启动)
  - [端到端测试](#端到端测试)
- [领域模型](#领域模型)
- [架构与设计决策](#架构与设计决策)
- [测试](#测试)
- [文档索引](#文档索引)
- [项目状态](#项目状态)
- [贡献](#贡献)

---

## 项目背景

很多用户每天面对"今天穿什么"时,习惯依赖记忆或冲动,而非对自身衣物的系统性盘点和利用。问题体现在:

- **遗忘** —— 很多买过的衣服被遗忘在衣橱深处,实际可穿的选项比记忆中的多;
- **搭配盲点** —— 用户的几个固定搭配套路里,其实错过了衣橱里更合适的组合;
- **重复穿** —— 缺少机制帮助用户避免短期内重复穿同一件(尤其在"来不及想"的高频场景)。

本项目构建一个移动端 App,围绕**让用户意识到并用好自己已有的衣物**这一核心价值,而非"教用户时尚"或"卖新衣服"。

## 核心特性

| 模块 | 关键能力 |
| --- | --- |
| 账号 | 邮箱注册 / 密码登录 / 密码重置;HttpOnly Cookie + CSRF Token 安全模型 |
| 衣物录入 | 拍照 + CV 自动识别(类别 / 主辅色 / 季节)+ 用户逐项确认;支持纯手动录入 |
| 衣橱 | 浏览 / 筛选(分类 / 季节 / 颜色 / tag)/ 编辑 / 软删除;图片按需替换 |
| 搭配(Outfit)| 多件组合 + 命名 + 场合(5 固定 + 自定义)+ 多选季节;默认私密,显式公开 |
| 穿着记录 | 标记今日所穿(必须组织为 Outfit);按日期倒序回看,日历视图;**创建后只读** |
| 主动推荐 | 选场合 + 拉实时天气(温度→冷暖带)→ Top-K 候选 + 分项评分;一键采纳为今日穿着 |
| 天气突变提醒 | 相比基线降温 / 升温 ≥ 8°C 时站内消息推送,附候选搭配,可在设置中关 |
| 复用与历史 | 把任意一次穿着存为新搭配;Outfit / 单品的"距上次穿 N 天"提示;30 天未穿高亮 |
| 灵感广场 | 浏览 / 筛选 / 排序公开搭配;**单向复制**(图片和属性快照至自己衣橱);复制通知;每日 30 次限流 |

## 用户故事覆盖

完整 55 条用户故事见 `.scratch/personalized-wardrobe-mvp/PRD.md`。MVP 已在以下能力上完成闭环:

- 账号与登录(故事 1–4)
- 衣物录入与衣橱管理(5–19)
- 搭配创建与管理(20–26)
- 穿着记录(27–31)
- 主动推荐 + 天气 + 突变提醒(32–42)
- 复用与历史(43–45)
- 灵感广场:公开 / 收回 / 浏览 / 复制 / 复制通知 / 排序发现(46–51)
- 错误与边缘降级(52–55)

## 技术栈

### 前端

- **框架**:Vue 3(Composition API + `<script setup>`)
- **构建**:Vite 5 + TypeScript 5
- **样式**:TailwindCSS 3 + PostCSS + Autoprefixer
- **状态**:Pinia
- **路由**:Vue Router 4(路由级懒加载 + 守卫)
- **HTTP**:Axios(拦截器统一注入 CSRF Token)
- **测试**:Vitest(单元)+ Playwright(E2E,Pixel 7 视口)
- **设计目标**:Mobile-First / PWA,可"添加到主屏"

### 后端

- **框架**:Python 3.11+ / FastAPI 0.115
- **ORM**:SQLAlchemy 2.x(Mapped / mapped_column 风格)
- **数据校验**:Pydantic v2
- **认证**:HttpOnly Cookie Session(`itsdangerous` URLSafe)+ bcrypt 密码哈希 + CSRF Token
- **图片存储**:本地文件系统(`backend/uploads/<user_id>/<uuid>.<ext>`),由 `/uploads` 静态托管
- **CV 接入**:`app/cv/base.py` 抽象为 Protocol;`MockCVProvider` 走 `sha256(seed)` 决定性算法,环境变量可控失败
- **天气接入**:`app/weather/` 包(Open-Meteo Provider + Mock + TTL 缓存 + 0.1° 精度 key)
- **数据库**:开发用 SQLite,生产建议切 Postgres
- **测试**:pytest + httpx,测试库 in-memory SQLite + StaticPool

### 仓库内工具与产物

- **推荐算法纯函数**:`backend/app/recommendation/recommendation.py`,从 `prototype/recommendation/` lift 上来,接口契约保持稳定
- **原型**:`prototype/` 保留推荐算法原型和录入 UI 三变体,作为历史参考
- **本地 issue 跟踪**:`.scratch/personalized-wardrobe-mvp/issues/`,每个实施 issue 配对 `-handoff.md`(AC + 设计 + 已知限制)

## 项目结构

```
Personalized-wardrobe/
├── backend/                    # FastAPI 后端
│   ├── app/
│   │   ├── main.py             # 入口 + CORS + 静态文件 + 路由挂载
│   │   ├── config.py           # Pydantic Settings
│   │   ├── database.py         # SQLAlchemy 引擎 / Session
│   │   ├── security.py         # bcrypt 密码哈希
│   │   ├── session.py          # itsdangerous URLSafe Session
│   │   ├── csrf.py             # CSRF Token 签发与校验
│   │   ├── storage.py          # 上传图片的写盘 / 读盘 / 删除 / 复制
│   │   ├── cv/                 # CV 抽象 + Mock Provider
│   │   ├── weather/            # 天气 Provider + 缓存 + 冷暖带映射
│   │   ├── models/             # SQLAlchemy ORM 模型
│   │   ├── schemas/            # Pydantic 响应 / 请求模型
│   │   ├── routers/            # 路由(auth / clothing / outfit / wear_record /
│   │   │                       #   recommendation / inbox / plaza / test_seed)
│   │   ├── recommendation/     # 纯函数推荐算法(契约稳定)
│   │   ├── cv_service.py       # 异步 CV 任务编排
│   │   └── deps.py             # FastAPI 依赖注入(current_user / db)
│   ├── tests/                  # pytest 单元 / 集成测试
│   ├── uploads/                # 运行时图片产物(gitignored)
│   ├── wardrobe.db             # 开发用 SQLite(gitignored)
│   └── requirements.txt
│
├── frontend/                   # Vue 3 + Vite 前端
│   ├── src/
│   │   ├── main.ts             # 应用挂载
│   │   ├── App.vue             # 根组件 + RouterView + ToastHost
│   │   ├── style.css           # Tailwind 入口
│   │   ├── api/client.ts       # Axios 实例 + CSRF 拦截器
│   │   ├── router/index.ts     # 路由表 + 守卫
│   │   ├── stores/             # Pinia:auth / wardrobe / outfit / wear /
│   │   │                       #   recommendation / inbox / plaza / toast
│   │   ├── views/              # 页面级组件(20 个)
│   │   ├── components/         # 复用组件(ToastHost / SaveAsOutfitModal / 等)
│   │   └── utils/              # 工具(评分轴表 / 穿着天数 / 推荐备注解析)
│   ├── package.json
│   └── vite.config.ts
│
├── e2e/                        # Playwright 端到端套件
│   ├── auth.spec.ts
│   ├── clothing-items.spec.ts
│   ├── cv-quick-confirm.spec.ts
│   ├── outfit-crud.spec.ts
│   ├── outfit-public-toggle.spec.ts
│   ├── recommendation.spec.ts
│   ├── score-explanation.spec.ts
│   ├── wear-record.spec.ts
│   ├── wear-reuse-history.spec.ts
│   ├── weather-integration.spec.ts
│   ├── weather-alert.spec.ts
│   ├── plaza-browse-and-copy.spec.ts
│   ├── plaza-copy-notification.spec.ts
│   ├── plaza-sort-and-discover.spec.ts
│   └── wardrobe-browse-edit.spec.ts
│
├── docs/                       # 项目文档
│   ├── adr/                    # 架构决策记录
│   │   ├── 0001-wear-record-requires-outfit.md
│   │   ├── 0002-outfit-private-by-default.md
│   │   └── 0003-recommend-context-season-explicit.md
│   ├── agents/                 # Agent 工作约定
│   │   ├── domain.md
│   │   ├── issue-tracker.md
│   │   └── triage-labels.md
│   └── CONTEXT.md → 已在仓库根
│
├── CONTEXT.md                  # 领域词汇表(glossary)
├── CLAUDE.md                   # Agent 协作约定
├── playwright.config.ts        # E2E 配置
├── package.json / package-lock.json
├── .gitignore
└── README.md                   # 本文件
```

## 快速开始

### 环境要求

- **Python** 3.11+
- **Node.js** 18+(推荐 LTS)
- **Git**
- 后端首次启动会自动在 `backend/wardrobe.db` 建表(无需手动迁移)

### 后端启动

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt

# 开发模式(CORS 允许 Vite 默认端口)
FRONTEND_ORIGIN=http://localhost:5173 \
  uvicorn app.main:app --reload --port 8000
```

启动后访问 `http://localhost:8000/health` 应返回 `{"message":"ok"}`。

OpenAPI 文档:`http://localhost:8000/docs`(Swagger UI)。

### 前端启动

```bash
cd frontend
npm install
npm run dev
# 默认监听 http://localhost:5173
```

> **环境变量**(可选):在 `frontend/.env.development` 中可覆盖 `VITE_API_BASE_URL`,默认指向 `http://localhost:8000`。

### 端到端测试

E2E 套件需要后端 + 前端同时运行。后端启动时需加两个环境变量以避免命中真实第三方:

```bash
# 终端 1:后端
cd backend
FRONTEND_ORIGIN=http://localhost:5173 \
WEATHER_PROVIDER=mock \
WEATHER_MOCK_TEMP=20.0 \
ALLOW_TEST_SEED=1 \
  uvicorn app.main:app --reload --port 8000

# 终端 2:前端
cd frontend
npm run dev

# 终端 3:E2E
npx playwright test
```

后端单元测试:

```bash
cd backend
pytest
```

## 领域模型

完整词汇表见 [`CONTEXT.md`](./CONTEXT.md)。九个核心实体:

| 实体 | 一句话说明 |
| --- | --- |
| **User** | 拥有独立衣橱和搭配集的个人 |
| **ClothingItem** | 用户衣橱中的一件具体实物(带图片、分类、颜色、季节) |
| **ClothingCategory** | 顶级分类枚举:上装 / 下装 / 外套 / 鞋 / 包 / 配饰 |
| **Color** | `primary`(必填)+ `secondary`(可选);如"深蓝"、"米白" |
| **Tag** | 用户附加的自由文本标签(风格 / 场景 / 品牌) |
| **Season** | 春 / 夏 / 秋 / 冬,多选 |
| **Outfit** | 多件 ClothingItem 组合,带场合和季节;默认私密 |
| **Occasion** | 5 固定值(上班 / 休闲 / 正式 / 运动 / 约会)+ 用户自建 |
| **WearRecord** | 一次穿着事件,必关联一个 Outfit(可单件) |

> **关键约束**:`WearRecord.outfit_id` 不可为空(故事 28 / ADR-0001);`Outfit.is_public` 默认 `False`(ADR-0002);`RecommendContext.season` 必显式传入,不能从日期推断(ADR-0003)。

## 架构与设计决策

三份已落地的 ADR(架构决策记录):

- [ADR-0001: WearRecord 必须关联 Outfit(无单品级 ad-hoc 标记)](./docs/adr/0001-wear-record-requires-outfit.md)
- [ADR-0002: Outfit 默认私密,显式公开(状态转换而非普通 PATCH)](./docs/adr/0002-outfit-private-by-default.md)
- [ADR-0003: RecommendContext.season 必须显式传入(不按日期推断)](./docs/adr/0003-recommend-context-season-explicit.md)

**架构原则**:

- 前端是纯客户端,通过 REST/JSON 与后端通信;后端不渲染页面。
- 认证用 HttpOnly Cookie + CSRF Token(非 localStorage),防 XSS 盗 token。
- 推荐算法拆为**纯函数** + **orchestrator**:`backend/app/recommendation/recommendation.py` 是纯模块(从 `prototype/` lift 上来,契约保持稳定),`backend/app/routers/recommendation.py` 负责 DB I/O + ORM 映射。
- 灵感广场的"复制"是**单向快照**:原作者后续修改 / 删除不影响已复制版本,新 ClothingItem 标 `source=COPIED`。
- 历史不可篡改:`WearRecord` 创建后只读,`PATCH` / `DELETE` 均不允许(避免推荐系统被反向利用)。

## 测试

- **后端单元 / 集成**:`backend/tests/`,使用 in-memory SQLite + StaticPool 隔离测试;`conftest.py` 暴露 `db` 公共 fixture。
- **E2E**:`e2e/`,Playwright 跑在 Pixel 7 视口,串行执行(`workers: 1`)以共享单一测试 DB。
- **测试原则**(见 PRD `Testing Decisions`):
  - 只测**外部行为**(输入→输出契约 / 业务规则),不测内部代码路径;
  - 不 mock 业务逻辑,只 mock 边界(DB / 第三方 CV / 第三方天气);
  - 用语义化 selector,文案改了测试不挂。

## 文档索引

- [`CONTEXT.md`](./CONTEXT.md) — 领域词汇表(Avoid 列明命名取舍)
- [`CLAUDE.md`](./CLAUDE.md) — Agent 协作约定(issue 跟踪 / triage 标签 / 领域文档位置)
- [`docs/adr/`](./docs/adr/) — 架构决策记录
- [`docs/agents/`](./docs/agents/) — Agent 工作约定(领域 / 跟踪 / triage)
- [`.scratch/personalized-wardrobe-mvp/PRD.md`](./.scratch/personalized-wardrobe-mvp/PRD.md) — MVP 产品需求文档(本地保留,不入库)
- [`.scratch/personalized-wardrobe-mvp/issues/`](./.scratch/personalized-wardrobe-mvp/issues/) — 实施 issues 与 handoff(本地保留,不入库)

## 项目状态

**当前进度:MVP 已完成 15 个 user-facing issues 的开发闭环**(账户 → 衣物录入 → 衣橱 → 搭配 CRUD → 穿着记录 → 推荐 → 评分解释 → 天气 → 天气突变推送 → 复用与历史 → 公开到广场 → 广场浏览复制 → 复制通知 → 排序发现)。

剩余**待校准**项(上线前必须做,见 PRD `Further Notes`):

- 推荐算法的评分权重(色彩协调 ±15/±8、场合 ±12、新颖度 ±8)是 prototype 阶段的猜测值,需用真实用户数据校准;
- 灵感广场"复制"是否会被滥用刷量?已实现 30/天 硬限流,后续可改 env / 滑动窗口;
- 天气突变阈值的具体数值(当前 8°C)需数据校准。

## 贡献

本项目按**垂直切片**推进,一次一个 issue,AFK 节奏。每个实施 issue 都有配对的 `-handoff.md`,记录:

- 已完成的验收标准(AC)
- 设计取舍(Why this shape)
- 已知限制 / 后续工作

> 仓库**未启用** GitHub Issues / PR 工作流(issue 跟踪走本地 `.scratch/`),如需贡献建议先在本地与维护者同步 issue 编号再开 PR。

# StockMind — AI 投资决策平台

> 不只是告诉你发生了什么，而是告诉你你该怎么做。

## 文档入口

- 系统功能说明：[`docs/system_guide.md`](docs/system_guide.md)

## 快速启动

### 1. 环境配置

```bash
# 复制环境变量
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local

# 编辑 .env，填入必填项：
# - ANTHROPIC_API_KEY  (必须)
# - TUSHARE_TOKEN      (A股行情，可选用于开发)
```

### 2. 启动数据库服务

```bash
docker-compose up -d
```

### 3. 启动后端

```bash
cd backend
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```

### 4. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问 http://localhost:3000 或 http://127.0.0.1:3000

---

## 项目结构

```
stockmind/
├── frontend/              # Next.js 14 前端
│   ├── app/
│   │   ├── portfolio/     # 持仓管理
│   │   ├── watchlist/     # 自选股分析
│   │   ├── insights/      # 主动洞察
│   │   └── chat/          # AI 对话
│   ├── components/
│   │   └── Sidebar.tsx
│   └── lib/api.ts         # API 客户端
│
├── backend/               # FastAPI 后端
│   ├── api/
│   │   ├── portfolio.py   # 持仓 CRUD
│   │   ├── watchlist.py   # 自选股
│   │   ├── insights.py    # 洞察推送
│   │   ├── chat.py        # AI 对话 SSE
│   │   └── stock.py       # 个股分析缓存
│   ├── models/            # SQLAlchemy ORM
│   ├── services/
│   │   ├── claude_service.py  # Claude API 调用
│   │   ├── market_data.py     # Tushare/AKShare
│   │   └── scoring.py         # 四维评分算法
│   ├── workers/           # 可选 Celery worker 入口
│   ├── config.py
│   └── main.py
│
├── docker-compose.yml     # PostgreSQL + Redis
├── .env.example
└── README.md
```

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | Next.js 16 + React 19 + Tailwind CSS 4 + ECharts |
| 后端 | FastAPI + SQLAlchemy + asyncpg |
| 数据库 | PostgreSQL (via Supabase 或本地) |
| 缓存/队列 | Redis + APScheduler（内置）+ Celery（可选） |
| 行情数据 | Tushare Pro + AKShare |
| AI | Claude API (sonnet-4-6 / haiku-4-5) |

## API 文档

启动后端后访问：http://localhost:8000/docs

## 运行说明

- 默认模式：后端启动后会直接拉起内置 APScheduler，适合单机开发。
- 可选模式：如需分布式后台任务，可额外启动 Celery worker：

```bash
cd backend
celery -A backend.workers.celery_app.celery_app worker -l info
```

## 免责声明

以上内容由 AI 生成，仅供参考，不构成投资建议。投资有风险，入市须谨慎。

-- StockMind 数据库初始化脚本

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 用户表
CREATE TABLE IF NOT EXISTS users (
    user_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email        TEXT UNIQUE NOT NULL,
    risk_profile TEXT DEFAULT 'balanced',  -- conservative / balanced / aggressive
    wechat_openid TEXT,
    created_at   TIMESTAMPTZ DEFAULT now(),
    updated_at   TIMESTAMPTZ DEFAULT now()
);

-- 投资组合表
CREATE TABLE IF NOT EXISTS portfolios (
    portfolio_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID REFERENCES users(user_id) ON DELETE CASCADE,
    name          TEXT DEFAULT '我的持仓',
    total_value   FLOAT DEFAULT 0,
    total_cost    FLOAT DEFAULT 0,
    risk_score    INT DEFAULT 50,
    health_score  INT DEFAULT 50,
    created_at    TIMESTAMPTZ DEFAULT now(),
    updated_at    TIMESTAMPTZ DEFAULT now()
);

-- 持仓表
CREATE TABLE IF NOT EXISTS holdings (
    holding_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID REFERENCES portfolios(portfolio_id) ON DELETE CASCADE,
    stock_code   TEXT NOT NULL,
    stock_name   TEXT,
    shares       INT NOT NULL,
    cost_price   FLOAT NOT NULL,
    current_price FLOAT DEFAULT 0,
    market_value  FLOAT DEFAULT 0,
    pnl_pct      FLOAT DEFAULT 0,
    weight       FLOAT DEFAULT 0,
    industry     TEXT,
    ai_signal    TEXT DEFAULT 'hold',  -- buy / hold / reduce / sell
    ai_reason    TEXT,
    created_at   TIMESTAMPTZ DEFAULT now(),
    updated_at   TIMESTAMPTZ DEFAULT now(),
    UNIQUE (portfolio_id, stock_code)
);

-- 交易记录表
CREATE TABLE IF NOT EXISTS trades (
    trade_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID REFERENCES portfolios(portfolio_id) ON DELETE CASCADE,
    stock_code   TEXT NOT NULL,
    stock_name   TEXT,
    trade_type   TEXT NOT NULL,  -- buy / sell
    shares       INT NOT NULL,
    price        FLOAT NOT NULL,
    amount       FLOAT NOT NULL,
    trade_date   DATE DEFAULT CURRENT_DATE,
    trade_reason TEXT,
    reason_type  TEXT,  -- ai_suggestion / manual / stop_loss / take_profit
    created_at   TIMESTAMPTZ DEFAULT now()
);

-- 自选股表
CREATE TABLE IF NOT EXISTS watchlist (
    watch_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID REFERENCES users(user_id) ON DELETE CASCADE,
    stock_code       TEXT NOT NULL,
    stock_name       TEXT,
    ai_score         INT DEFAULT 0,
    signal           TEXT DEFAULT 'wait',  -- buy / wait / avoid
    signal_title     TEXT,
    signal_reason    TEXT,
    suggested_weight TEXT,
    reference_price  TEXT,
    stop_loss        TEXT,
    key_risks        JSONB DEFAULT '[]',
    alert_condition  JSONB DEFAULT '{}',
    last_scanned_at  TIMESTAMPTZ,
    created_at       TIMESTAMPTZ DEFAULT now(),
    UNIQUE (user_id, stock_code)
);

-- 个股分析缓存表
CREATE TABLE IF NOT EXISTS stock_analysis (
    stock_code      TEXT PRIMARY KEY,
    stock_name      TEXT,
    current_price   FLOAT,
    pe_ttm          FLOAT,
    pb              FLOAT,
    pe_percentile   FLOAT,
    pb_percentile   FLOAT,
    profit_trend    JSONB DEFAULT '{}',
    north_flow_5d   FLOAT,
    risk_flags      JSONB DEFAULT '[]',
    ai_summary      TEXT,
    updated_at      TIMESTAMPTZ DEFAULT now()
);

-- 主动洞察推送表
CREATE TABLE IF NOT EXISTS insights (
    insight_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID REFERENCES users(user_id) ON DELETE CASCADE,
    urgency       TEXT NOT NULL,  -- urgent / warn / opportunity / info
    title         TEXT NOT NULL,
    body          TEXT NOT NULL,
    actions       JSONB DEFAULT '[]',
    related_stock TEXT,
    triggered_at  TIMESTAMPTZ DEFAULT now(),
    is_read       BOOLEAN DEFAULT false,
    is_adopted    BOOLEAN,
    outcome_pct   FLOAT
);

-- 价格/信号提醒表
CREATE TABLE IF NOT EXISTS alerts (
    alert_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        UUID REFERENCES users(user_id) ON DELETE CASCADE,
    stock_code     TEXT NOT NULL,
    condition_type TEXT NOT NULL,  -- price_above / price_below / signal_change / volume_spike
    threshold      FLOAT,
    triggered      BOOLEAN DEFAULT false,
    triggered_at   TIMESTAMPTZ,
    created_at     TIMESTAMPTZ DEFAULT now()
);

-- AI 对话记录表
CREATE TABLE IF NOT EXISTS conversations (
    conv_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            UUID REFERENCES users(user_id) ON DELETE CASCADE,
    messages           JSONB DEFAULT '[]',
    portfolio_snapshot JSONB DEFAULT '{}',
    created_at         TIMESTAMPTZ DEFAULT now(),
    updated_at         TIMESTAMPTZ DEFAULT now()
);

-- 索引
CREATE INDEX IF NOT EXISTS idx_holdings_portfolio ON holdings(portfolio_id);
CREATE INDEX IF NOT EXISTS idx_watchlist_user ON watchlist(user_id);
CREATE INDEX IF NOT EXISTS idx_insights_user ON insights(user_id);
CREATE INDEX IF NOT EXISTS idx_insights_unread ON insights(user_id, is_read) WHERE is_read = false;
CREATE INDEX IF NOT EXISTS idx_trades_portfolio ON trades(portfolio_id);
CREATE INDEX IF NOT EXISTS idx_alerts_user ON alerts(user_id);

-- 插入演示用户
INSERT INTO users (user_id, email, risk_profile)
VALUES ('00000000-0000-0000-0000-000000000001', 'demo@stockmind.ai', 'balanced')
ON CONFLICT DO NOTHING;

INSERT INTO portfolios (portfolio_id, user_id, name)
VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000001', '我的持仓')
ON CONFLICT DO NOTHING;

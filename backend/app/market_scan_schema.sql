CREATE TABLE market_instruments (
    symbol text PRIMARY KEY CHECK (symbol ~ '^[0-9]{6}\.(SH|SZ|BJ)$'),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
    exchange text NOT NULL CHECK (exchange IN ('SH', 'SZ', 'BJ')),
    board text NOT NULL DEFAULT '',
    sector text NOT NULL DEFAULT '',
    is_st boolean,
    is_active boolean NOT NULL DEFAULT true,
    source text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE market_scan_snapshots (
    id uuid PRIMARY KEY,
    trade_date date NOT NULL,
    reported_trade_date date,
    captured_at timestamptz NOT NULL,
    source text NOT NULL,
    history_source text NOT NULL DEFAULT '',
    theme_source text NOT NULL DEFAULT '',
    theme_flow_source text NOT NULL DEFAULT '',
    flow_source text NOT NULL DEFAULT '',
    status text NOT NULL CHECK (status IN ('complete', 'partial')),
    universe_complete boolean NOT NULL,
    history_coverage_count integer NOT NULL DEFAULT 0 CHECK (history_coverage_count >= 0),
    universe_count integer NOT NULL CHECK (universe_count >= 0),
    coverage_count integer NOT NULL CHECK (coverage_count BETWEEN 0 AND universe_count),
    suspended_count integer NOT NULL CHECK (suspended_count BETWEEN 0 AND universe_count),
    missing_count integer NOT NULL CHECK (missing_count BETWEEN 0 AND universe_count),
    up_count integer NOT NULL CHECK (up_count >= 0),
    down_count integer NOT NULL CHECK (down_count >= 0),
    flat_count integer NOT NULL CHECK (flat_count >= 0),
    market_change_pct numeric(12,6),
    CHECK (coverage_count + suspended_count + missing_count = universe_count),
    CHECK (status <> 'complete' OR (universe_complete AND missing_count = 0))
);

CREATE INDEX market_scan_snapshots_latest ON market_scan_snapshots (trade_date DESC, captured_at DESC);
CREATE INDEX market_scan_snapshots_source ON market_scan_snapshots (source, trade_date DESC);

CREATE TABLE market_daily_bars (
    source text NOT NULL,
    symbol text NOT NULL REFERENCES market_instruments (symbol),
    trade_date date NOT NULL,
    open numeric(16,4) NOT NULL CHECK (open > 0),
    high numeric(16,4) NOT NULL,
    low numeric(16,4) NOT NULL CHECK (low > 0),
    close numeric(16,4) NOT NULL CHECK (close > 0),
    preclose numeric(16,4) CHECK (preclose > 0),
    volume bigint NOT NULL CHECK (volume >= 0),
    amount numeric(20,2) NOT NULL CHECK (amount >= 0),
    turnover_rate numeric(12,6) CHECK (turnover_rate >= 0),
    volume_ratio numeric(12,6) CHECK (volume_ratio >= 0),
    pct_change numeric(12,6),
    estimated_net_flow numeric(20,2),
    estimated_main_flow numeric(20,2),
    estimated_flow_ratio numeric(12,6),
    flow_as_of date,
    at_upper_limit boolean,
    PRIMARY KEY (source, symbol, trade_date),
    CHECK (high >= GREATEST(open, close) AND low <= LEAST(open, close))
);

CREATE INDEX market_daily_bars_history ON market_daily_bars (source, symbol, trade_date DESC);

CREATE TABLE market_scan_universe (
    snapshot_id uuid NOT NULL REFERENCES market_scan_snapshots (id) ON DELETE CASCADE,
    symbol text NOT NULL REFERENCES market_instruments (symbol),
    quote_status text NOT NULL CHECK (quote_status IN ('quoted', 'suspended', 'missing')),
    PRIMARY KEY (snapshot_id, symbol)
);

CREATE TABLE market_scan_quotes (
    snapshot_id uuid NOT NULL REFERENCES market_scan_snapshots (id) ON DELETE CASCADE,
    symbol text NOT NULL,
    quote_source text NOT NULL,
    vendor_time timestamptz NOT NULL,
    close numeric(16,4) NOT NULL CHECK (close > 0),
    pct_change numeric(12,6),
    amount numeric(20,2) NOT NULL CHECK (amount >= 0),
    volume bigint NOT NULL CHECK (volume >= 0),
    turnover_rate numeric(12,6) CHECK (turnover_rate >= 0),
    volume_ratio numeric(12,6) CHECK (volume_ratio >= 0),
    estimated_main_flow numeric(20,2),
    estimated_main_flow_pct numeric(12,6),
    open_price numeric(16,4) CHECK (open_price > 0),
    high_price numeric(16,4) CHECK (high_price > 0),
    low_price numeric(16,4) CHECK (low_price > 0),
    preclose numeric(16,4) CHECK (preclose > 0),
    at_upper_limit boolean,
    PRIMARY KEY (snapshot_id, symbol),
    FOREIGN KEY (snapshot_id, symbol)
        REFERENCES market_scan_universe (snapshot_id, symbol) ON DELETE CASCADE,
    CHECK (high_price IS NULL OR high_price >= close),
    CHECK (low_price IS NULL OR low_price <= close),
    CHECK (open_price IS NULL OR high_price IS NULL OR high_price >= open_price),
    CHECK (open_price IS NULL OR low_price IS NULL OR low_price <= open_price),
    CHECK (high_price IS NULL OR low_price IS NULL OR high_price >= low_price)
);

CREATE INDEX market_scan_quotes_rank ON market_scan_quotes (snapshot_id, pct_change DESC, amount DESC);

CREATE TABLE market_scan_instruments (
    snapshot_id uuid NOT NULL REFERENCES market_scan_snapshots (id) ON DELETE CASCADE,
    symbol text NOT NULL REFERENCES market_instruments (symbol),
    name text NOT NULL,
    is_st boolean,
    is_active boolean NOT NULL,
    sector text NOT NULL DEFAULT '',
    board text NOT NULL DEFAULT '',
    PRIMARY KEY (snapshot_id, symbol)
);

CREATE INDEX market_scan_instruments_name ON market_scan_instruments (snapshot_id, name);

CREATE TABLE market_scan_themes (
    snapshot_id uuid NOT NULL REFERENCES market_scan_snapshots (id) ON DELETE CASCADE,
    theme_key text NOT NULL,
    name text NOT NULL,
    rank integer NOT NULL CHECK (rank > 0),
    heat_score numeric(16,6),
    pct_change numeric(12,6),
    reported_amount numeric(20,2) CHECK (reported_amount >= 0),
    advancing_count integer CHECK (advancing_count >= 0),
    declining_count integer CHECK (declining_count >= 0),
    limit_up_count integer CHECK (limit_up_count >= 0),
    limit_down_count integer CHECK (limit_down_count >= 0),
    leader_symbol text,
    leader_name text,
    estimated_net_flow numeric(20,2),
    estimated_main_flow numeric(20,2),
    estimated_flow_ratio numeric(12,6),
    PRIMARY KEY (snapshot_id, theme_key),
    UNIQUE (snapshot_id, rank)
);

CREATE TABLE market_scan_theme_members (
    snapshot_id uuid NOT NULL,
    theme_key text NOT NULL,
    symbol text NOT NULL,
    member_rank integer CHECK (member_rank > 0),
    PRIMARY KEY (snapshot_id, theme_key, symbol),
    FOREIGN KEY (snapshot_id, theme_key)
        REFERENCES market_scan_themes (snapshot_id, theme_key) ON DELETE CASCADE,
    FOREIGN KEY (snapshot_id, symbol)
        REFERENCES market_scan_universe (snapshot_id, symbol) ON DELETE CASCADE
);

CREATE INDEX market_scan_theme_members_by_symbol ON market_scan_theme_members (snapshot_id, symbol);


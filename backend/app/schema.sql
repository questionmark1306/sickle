CREATE TABLE stocks (
    symbol text PRIMARY KEY CHECK (symbol ~ '^[0-9]{6}\.(SH|SZ|BJ)$'),
    name text NOT NULL,
    sector text NOT NULL DEFAULT ''
);

CREATE TABLE watchlist (
    symbol text PRIMARY KEY REFERENCES stocks (symbol),
    note text NOT NULL DEFAULT '',
    added_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE price_bars (
    symbol text NOT NULL REFERENCES stocks (symbol),
    trade_date date NOT NULL,
    open numeric(16, 4) NOT NULL CHECK (open > 0),
    high numeric(16, 4) NOT NULL,
    low numeric(16, 4) NOT NULL CHECK (low > 0),
    close numeric(16, 4) NOT NULL CHECK (close > 0),
    volume bigint NOT NULL CHECK (volume >= 0),
    source text NOT NULL CHECK (source IN ('demo', 'csv', 'baostock')),
    PRIMARY KEY (symbol, trade_date),
    CHECK (high >= GREATEST(open, close) AND low <= LEAST(open, close))
);

CREATE TABLE decisions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol text NOT NULL REFERENCES stocks (symbol),
    action text NOT NULL CHECK (action IN ('watch', 'buy', 'hold', 'reduce', 'sell', 'avoid')),
    thesis text NOT NULL,
    decision_date date NOT NULL,
    price numeric(16, 4) CHECK (price > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX decisions_recent ON decisions (decision_date DESC, id DESC);

CREATE TABLE data_checks (
    id uuid PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('coverage', 'sync')),
    checked_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX data_checks_recent ON data_checks (checked_at DESC);
CREATE INDEX data_checks_kind_recent ON data_checks (kind, checked_at DESC);

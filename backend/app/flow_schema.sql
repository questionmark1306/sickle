CREATE TABLE flow_day_bars (
    symbol text NOT NULL REFERENCES stocks (symbol),
    trade_date date NOT NULL,
    amount numeric(20,2) NOT NULL CHECK (amount >= 0),
    turnover_rate numeric(12,6) CHECK (turnover_rate >= 0),
    change_pct numeric(12,6),
    volume bigint NOT NULL CHECK (volume >= 0),
    PRIMARY KEY (symbol, trade_date)
);

CREATE TABLE flow_net_daily (
    symbol text NOT NULL REFERENCES stocks (symbol),
    trade_date date NOT NULL,
    source text NOT NULL CHECK (char_length(source) BETWEEN 1 AND 80 AND btrim(source) = source),
    net_amount numeric(20,2) NOT NULL,
    main_net_amount numeric(20,2),
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (symbol, trade_date, source)
);

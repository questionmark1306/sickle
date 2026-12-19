CREATE TABLE paper_run (
    id integer PRIMARY KEY CHECK (id = 1),
    status text NOT NULL CHECK (status IN ('scheduled','active','liquidating','completed')),
    created_at timestamptz NOT NULL,
    earliest_session date NOT NULL,
    next_session date,
    signal_cutoff date NOT NULL,
    signal_session date,
    latest_session date,
    sessions_elapsed integer NOT NULL DEFAULT 0 CHECK (sessions_elapsed BETWEEN 0 AND 20),
    initial_cash numeric(18,2) NOT NULL,
    cash numeric(18,2) NOT NULL CHECK (cash >= 0),
    CHECK (signal_session <= signal_cutoff),
    CHECK (next_session >= earliest_session),
    CHECK (latest_session >= earliest_session)
);

CREATE TABLE paper_positions (
    run_id integer NOT NULL REFERENCES paper_run (id),
    symbol text NOT NULL,
    shares integer NOT NULL CHECK (shares > 0 AND shares % 100 = 0),
    entry_price numeric(16,4) NOT NULL,
    entry_date date NOT NULL,
    entry_fees numeric(18,2) NOT NULL,
    last_price numeric(16,4) NOT NULL,
    pending_exit text,
    PRIMARY KEY (run_id, symbol)
);

CREATE TABLE paper_entry_orders (
    run_id integer NOT NULL REFERENCES paper_run (id),
    signal_date date NOT NULL,
    symbol text NOT NULL,
    shares integer NOT NULL CHECK (shares > 0 AND shares % 100 = 0),
    rank integer NOT NULL CHECK (rank BETWEEN 1 AND 3),
    PRIMARY KEY (run_id, signal_date, rank),
    UNIQUE (run_id, signal_date, symbol)
);

CREATE TABLE paper_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id integer NOT NULL REFERENCES paper_run (id),
    date date NOT NULL,
    symbol text,
    kind text NOT NULL CHECK (kind IN ('signal','skip','buy','sell','defer','holding','session')),
    reason text NOT NULL,
    shares integer,
    price numeric(16,4),
    fees numeric(18,2),
    realized_pnl numeric(18,2)
);

CREATE INDEX paper_events_recent ON paper_events (run_id, id DESC);

CREATE TABLE paper_equity (
    run_id integer NOT NULL REFERENCES paper_run (id),
    date date NOT NULL,
    cash numeric(18,2) NOT NULL,
    market_value numeric(18,2) NOT NULL,
    equity numeric(18,2) NOT NULL,
    PRIMARY KEY (run_id, date)
);

CREATE TABLE themes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80 AND btrim(name) = name),
    description text NOT NULL DEFAULT '' CHECK (char_length(description) <= 1000),
    source text NOT NULL CHECK (source IN ('curated', 'manual'))
);

CREATE UNIQUE INDEX themes_name_unique ON themes (lower(name));

CREATE TABLE theme_members (
    theme_id bigint NOT NULL REFERENCES themes (id) ON DELETE CASCADE,
    symbol text NOT NULL REFERENCES stocks (symbol),
    source text NOT NULL CHECK (source IN ('curated', 'manual')),
    PRIMARY KEY (theme_id, symbol)
);

INSERT INTO themes (name, description, source) VALUES
    ('新能源车产业链', '观察新能源汽车整车与动力电池环节的代表公司。', 'curated'),
    ('动力电池', '观察动力电池电芯、电池包及整车厂的自供布局。', 'curated'),
    ('白酒', '观察白酒生产与销售企业。', 'curated'),
    ('大金融', '观察银行与保险板块的代表公司。', 'curated');

INSERT INTO stocks (symbol, name, sector) VALUES
    ('002594.SZ', '比亚迪', '汽车'),
    ('300750.SZ', '宁德时代', '电力设备'),
    ('600519.SH', '贵州茅台', '食品饮料'),
    ('600036.SH', '招商银行', '银行'),
    ('601318.SH', '中国平安', '非银金融')
ON CONFLICT (symbol) DO NOTHING;

INSERT INTO theme_members (theme_id, symbol, source)
SELECT themes.id, seeded.symbol, 'curated'
  FROM (VALUES
      ('新能源车产业链', '002594.SZ'),
      ('新能源车产业链', '300750.SZ'),
      ('动力电池', '002594.SZ'),
      ('动力电池', '300750.SZ'),
      ('白酒', '600519.SH'),
      ('大金融', '600036.SH'),
      ('大金融', '601318.SH')
  ) AS seeded(theme_name, symbol)
  JOIN themes ON themes.name = seeded.theme_name;

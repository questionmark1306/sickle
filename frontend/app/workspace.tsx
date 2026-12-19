"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  actionNames, changeTone, formatPrice, formatTimestamp, formatVolume, request,
  type Dashboard, type DataJob, type DataStatus, type Decision, type Prices, type WatchItem,
} from "./data";
import FormDialog, { type ModalType } from "./forms";
import { Icon } from "./icons";
import MarketChart from "./market-chart";
import PaperDesk from "./paper-desk";
import { Delta, SourceLabel } from "./quote-fields";
import FlowsDesk from "./flows-desk";
import ResearchDesk from "./research-desk";

const navigation = [
  { id: "overview", name: "全市场", icon: "chart" },
  { id: "watchlist", name: "自选", icon: "grid" },
  { id: "themes", name: "热题材", icon: "tag" },
  { id: "flows", name: "资金观察", icon: "pulse" },
  { id: "paper", name: "模拟盘", icon: "pulse" },
  { id: "decisions", name: "决策", icon: "book" },
  { id: "research", name: "策略研究", icon: "file" },
  { id: "data", name: "数据管理", icon: "database" },
] as const;
type View = typeof navigation[number]["id"];
type Theme = "dark" | "light";
type SnapshotStatus = "ready" | "partial" | "stale" | "unavailable";
type MarketSignal = "hot_theme_momentum" | "volume_breakout" | "volume_selloff" | "volume_surge_unconfirmed" | "normal" | "insufficient_history" | "unavailable" | "st_excluded" | "upper_limit_excluded";

interface MarketStock {
  rank: number;
  member_rank?: number;
  symbol: string;
  name: string;
  exchange: string | null;
  board: string | null;
  sector: string | null;
  trade_date: string | null;
  quote_status: string | null;
  source: string | null;
  close: number | null;
  pct_change: number | null;
  turnover_rate: number | null;
  amount: number | null;
  volume_ratio?: number | null;
  average_amount_20: number | null;
  amount_ratio: number | null;
  average_turnover_rate_20: number | null;
  turnover_rate_ratio: number | null;
  candidate: boolean;
  signal: MarketSignal | null;
  signal_score: number | null;
  reasons: string[];
  is_stale: boolean;
  st_status_source?: "provider" | "name_prefix" | "unknown";
  at_upper_limit?: boolean | null;
  hot_theme_rank?: number | null;
  hot_theme_names?: string[];
  history_coverage?: boolean;
  signal_coverage?: boolean;
  score_basis?: string | null;
  estimated_net_flow_cny?: number | null;
  estimated_main_flow_cny?: number | null;
  estimated_flow_ratio_pct?: number | null;
  flow_source?: string | null;
  flow_as_of?: string | null;
  theme_names?: string[];
}

interface MarketThemeSummary {
  rank: number;
  name: string;
  provider_key: string;
  heat_score: number | null;
  pct_change: number | null;
  amount: number | null;
  reported_amount_cny?: number | null;
  estimated_flow_ratio_pct?: number | null;
  advancing_count?: number | null;
  declining_count?: number | null;
  limit_up_count?: number | null;
  limit_down_count?: number | null;
  leader_symbol?: string | null;
  leader_name?: string | null;
  breadth_score?: number | null;
  up_amount: number | null;
  down_amount: number | null;
  flat_amount: number | null;
  unclassified_amount: number | null;
  member_count: number;
  coverage_count: number;
  history_coverage_count?: number;
  signal_coverage_count?: number;
  members_url?: string;
  estimated_net_flow_cny?: number | null;
  estimated_main_flow_cny?: number | null;
  flow_source?: string | null;
  flow_as_of?: string | null;
}

interface MarketOverview {
  as_of: string | null;
  reported_trade_date?: string | null;
  source: string | null;
  theme_source?: string | null;
  flow_source?: string | null;
  theme_flow_source?: string | null;
  status: SnapshotStatus;
  universe_count: number;
  coverage_count: number;
  coverage_pct: number;
  captured_at: string | null;
  stale_after: string | null;
  market_change_pct: number | null;
  up_count: number;
  down_count: number;
  flat_count: number;
  suspended_count: number;
  missing_count: number;
  history_coverage_count?: number;
  signal_coverage_count?: number;
  themes: MarketThemeSummary[];
}

interface MarketPage<T> {
  as_of: string | null;
  source: string | null;
  theme_source?: string | null;
  status: SnapshotStatus;
  universe_count?: number;
  coverage_count?: number;
  coverage_pct?: number;
  total: number;
  items: T[];
}

const marketSignals: Record<MarketSignal, string> = {
  hot_theme_momentum: "热题材动量",
  volume_breakout: "放量上行",
  volume_selloff: "放量回落",
  volume_surge_unconfirmed: "放量待确认",
  normal: "成交常态",
  insufficient_history: "历史不足",
  unavailable: "不可用",
  st_excluded: "ST 已排除",
  upper_limit_excluded: "涨停不可买",
};

const snapshotNames: Record<SnapshotStatus, string> = {
  ready: "已更新",
  partial: "覆盖不全",
  stale: "快照较早",
  unavailable: "暂无快照",
};

function marketAmount(value: number | null | undefined) {
  return value == null ? "—" : formatVolume(value) + " 元";
}

function marketSignedAmount(value: number | null | undefined) {
  if (value == null) return "—";
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${formatVolume(Math.abs(value))} 元`;
}

function marketPercent(value: number | null | undefined) {
  if (value == null) return "—";
  return (value > 0 ? "+" : "") + value.toFixed(2) + "%";
}

function EmptyState({ icon, title, detail }: { icon: "chart" | "book" | "database"; title: string; detail: string }) {
  return <div className="empty-state"><span className="empty-icon"><Icon name={icon} /></span><strong>{title}</strong><p>{detail}</p></div>;
}

function Watchlist({
  stocks, selected, onSelect, onAdd,
}: {
  stocks: WatchItem[]; selected: string; onSelect: (symbol: string) => void; onAdd: () => void;
}) {
  return (
    <section className="watch-panel" aria-labelledby="watch-title">
      <header className="watch-header">
        <div className="section-title"><h2 id="watch-title">我的自选</h2><span className="count mono">{stocks.length}</span></div>
        <button type="button" className="icon-button" onClick={onAdd} title="添加自选股" aria-label="添加自选股"><Icon name="plus" size={21} /></button>
      </header>
      {stocks.length > 0 ? (
        <>
          <div className="watch-heading"><span>股票</span><span>最近收盘</span><span>涨跌幅</span></div>
          <ul className="watch-list">
            {stocks.map((stock) => (
              <li key={stock.symbol}>
                <button type="button" aria-pressed={selected === stock.symbol} onClick={() => onSelect(stock.symbol)} className="watch-row">
                  <span>
                    <b>{stock.name}</b>
                    <span className="watch-meta"><small className="mono">{stock.symbol}</small>{stock.source === "demo" && <em>示例</em>}</span>
                  </span>
                  <b className="watch-price mono">{formatPrice(stock.last_close)}</b>
                  <Delta value={stock.change_pct} />
                </button>
              </li>
            ))}
          </ul>
          <div className="panel-foot"><Icon name="info" size={15} />按各股最近交易日显示</div>
          {stocks.length > 3 && <div className="watch-scroll-note">滑动自选列表查看更多股票</div>}
        </>
      ) : <EmptyState icon="chart" title="还没有自选股" detail="点击右上角的加号添加股票。" />}
    </section>
  );
}

function StockChart({
  stock, prices, error, revision, retry, report, edit, remove, theme,
}: {
  stock?: WatchItem; prices: Prices | null; error: string | null; revision: number;
  retry: () => void; report: () => void; edit: () => void; remove: () => void; theme: Theme;
}) {
  if (!stock) {
    return <section className="chart-panel no-symbol"><EmptyState icon="chart" title="暂无个股行情" detail="添加自选股后，在此查看它的日线。" /></section>;
  }
  const bars = prices?.bars ?? [];
  const source = prices ? prices.source : stock.source;
  return (
    <section className="chart-panel" aria-labelledby="stock-title">
      <header className="chart-header">
        <div className="heading-stack">
          <div className="stock-title"><h2 id="stock-title">{stock.name}</h2><span className="ticker-id mono">{stock.symbol}</span></div>
          {stock.sector && <div className="stock-meta">{stock.sector}</div>}
        </div>
        <div className="icon-actions">
          <button type="button" className="icon-button" title="编辑自选股" aria-label="编辑自选股" onClick={edit}><Icon name="pencil" size={18} /></button>
          <button type="button" className="icon-button" title="移出自选股" aria-label="移出自选股" onClick={remove}><Icon name="trash" size={18} /></button>
        </div>
      </header>
      <div className="quote">
        <span className="quote-price mono">{formatPrice(stock.last_close)}</span>
        {stock.last_close != null && <span className="quote-unit">元</span>}
        <span className={`quote-change ${changeTone(stock.change_pct)}`}><Delta value={stock.change_pct} /></span>
        <div className="quote-date">
          <SourceLabel source={source} />
          {(prices?.latest_date || stock.last_date) && <time className="mono" dateTime={prices?.latest_date || stock.last_date || undefined}>{prices?.latest_date || stock.last_date}</time>}
          {source === "baostock" && <span>不复权</span>}
        </div>
      </div>
      {source === "demo" && <div className="sample-note"><Icon name="info" size={16} />图表与报价使用模拟示例数据。</div>}
      {error ? (
        <div className="chart-placeholder"><p role="alert">{error}</p><button className="button secondary" type="button" onClick={retry}>重试</button></div>
      ) : !prices ? <div className="chart-placeholder" aria-busy="true">正在读取日线…</div> : bars.length ? (
        <MarketChart key={`${stock.symbol}:${revision}`} bars={bars} theme={theme} />
      ) : <div className="chart-placeholder"><EmptyState icon="chart" title="没有该股票的日线" detail="前往数据管理同步行情或导入 CSV。" /></div>}
      <footer className="chart-footer">
        <span>{stock.note || "日 K 线与成交量"}</span>
        <button className="text-button" type="button" onClick={report}><Icon name="pencil" size={16} />记录决策</button>
      </footer>
    </section>
  );
}

function Decisions({
  decisions, expanded, onExpand, onAdd, onDelete, canAdd, stocks,
}: {
  decisions: Decision[]; expanded: boolean; onExpand: () => void; onAdd: () => void;
  onDelete: (decision: Decision) => void; canAdd: boolean; stocks: WatchItem[];
}) {
  const [filter, setFilter] = useState("");
  const visible = expanded ? decisions.filter((decision) => !filter || decision.symbol === filter) : decisions.slice(0, 3);
  const symbols = Array.from(new Map(decisions.map((decision) => [decision.symbol, decision.name])));

  return (
    <section className="panel" aria-labelledby="decisions-title">
      <header className="panel-header">
        <div className="section-title"><h2 id="decisions-title">{expanded ? "全部决策" : "近期决策"}</h2><span className="count mono">{decisions.length}</span></div>
        {expanded ? (
          <label className="filter"><span className="sr-only">按股票筛选</span><select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="">全部股票</option>
            {symbols.map(([symbol, name]) => <option key={symbol} value={symbol}>{name || stocks.find((stock) => stock.symbol === symbol)?.name || symbol}</option>)}
          </select></label>
        ) : <button className="text-button" type="button" onClick={onExpand}>查看日志<Icon name="arrow" size={17} /></button>}
      </header>
      {visible.length === 0 ? (
        <div className="journal-empty">
          <EmptyState icon="book" title={filter ? "该股票没有决策" : "还没有决策记录"} detail={filter ? "更换股票筛选条件。" : "记录观察、买卖计划与背后的理由。"} />
          {!filter && <button className="button secondary" type="button" onClick={onAdd} disabled={!canAdd}><Icon name="plus" size={17} />记录决策</button>}
        </div>
      ) : (
        <ul className="decision-list">
          {visible.map((decision) => (
            <li key={decision.id} className="decision-row">
              <div className={`decision-action action-${decision.action}`}>{actionNames[decision.action]}</div>
              <div className="decision-content">
                <strong>{decision.name || decision.symbol}</strong><span className="mono decision-symbol">{decision.symbol}</span>
                <p>{decision.thesis}</p>
              </div>
              <div className="decision-date"><time className="mono" dateTime={decision.decision_date}>{decision.decision_date}</time>{decision.price != null && <span className="mono">¥{formatPrice(decision.price)}</span>}</div>
              {expanded && <button type="button" className="icon-button" title="删除决策记录" aria-label={`删除 ${decision.name} 的决策记录`} onClick={() => onDelete(decision)}><Icon name="trash" size={18} /></button>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Coverage({ data }: { data: DataStatus }) {
  const total = data.watchlist_count;
  const counts = [
    { key: "real", name: "已接入", count: data.baostock_count + data.csv_count },
    { key: "demo", name: "示例", count: data.demo_count },
    { key: "missing", name: "缺少行情", count: data.missing_count },
  ];
  return (
    <>
      <div className="coverage-bar" aria-hidden="true">
        {counts.map(({ key, count }) => <span key={key} className={`coverage-${key}`} style={{ flexGrow: count }} />)}
      </div>
      <div className="coverage-legend">
        {counts.map(({ key, name, count }) => <span key={key}><i className={`coverage-${key}`} />{name}<b className="mono">{count}</b></span>)}
      </div>
      <small className="coverage-caption">覆盖自选股 · {total} 只</small>
    </>
  );
}

function DataManager({
  data, stocks, job, onCheck, onRefresh, onImport, onStock,
}: {
  data: DataStatus; stocks: WatchItem[]; job: string; onCheck: () => void; onRefresh: () => void;
  onImport: () => void; onStock: (symbol: string) => void;
}) {
  return (
    <div className="data-grid">
      <section className="panel" aria-labelledby="source-title">
        <header className="panel-header"><h2 id="source-title">行情来源</h2></header>
        <div className="data-body">
          <div className="data-source"><span className="data-icon"><Icon name="database" /></span><div><h3>BaoStock 沪深日线</h3><p>{data.baostock_enabled ? "工作日 18:00 自动同步（北京时间）" : "自动采集未启用"}</p></div></div>
          <dl className="data-list"><div><dt>已接入</dt><dd className="mono">{data.baostock_count} 只</dd></div><div><dt>最新交易日</dt><dd className="mono">{data.latest_baostock_date || "—"}</dd></div><div><dt>最近同步</dt><dd className="mono">{formatTimestamp(data.last_sync_at)}</dd></div></dl>
          <button className="button secondary" type="button" onClick={onRefresh} disabled={!data.baostock_enabled || !!job || !stocks.length}><Icon name="refresh" size={17} />{job === "refresh" ? "同步中…" : "同步日线"}</button>
        </div>
        <div className="data-body">
          <div className="data-source"><span className="data-icon"><Icon name="file" /></span><div><h3>手动导入 CSV</h3><p>支持上交所、深交所与北交所股票。</p></div></div>
          <dl className="data-list"><div><dt>已导入</dt><dd className="mono">{data.csv_count} 只</dd></div><div><dt>最新交易日</dt><dd className="mono">{data.latest_csv_date || "—"}</dd></div></dl>
          <button className="button secondary" type="button" onClick={onImport} disabled={!stocks.length}><Icon name="upload" size={17} />导入 CSV</button>
        </div>
      </section>
      <section className="panel data-coverage" aria-labelledby="checks-title">
        <header className="panel-header"><h2 id="checks-title">覆盖检查</h2></header>
        <div className="data-body">
          <Coverage data={data} />
          <dl className="data-list"><div><dt>上次检查</dt><dd className="mono">{formatTimestamp(data.last_check_at)}</dd></div></dl>
          <button className="button secondary" type="button" onClick={onCheck} disabled={!!job}><Icon name="check" size={17} />{job === "check" ? "检查中…" : "检查覆盖"}</button>
        </div>
      </section>
      <section className="panel source-list-panel" aria-labelledby="assigned-title">
        <header className="panel-header"><h2 id="assigned-title">自选股数据明细</h2></header>
        {stocks.length ? <ul className="source-list">{stocks.map((stock) => (
          <li key={stock.symbol}><button className="source-row" type="button" onClick={() => onStock(stock.symbol)}>
            <span><strong>{stock.name}</strong><small className="mono">{stock.symbol}</small></span>
            <SourceLabel source={stock.source}/>
            <time className="mono">{stock.last_date || "—"}</time>
            <Icon name="chevron" size={15} />
          </button></li>
        ))}</ul> : <EmptyState icon="database" title="没有股票数据" detail="先在工作台添加自选股。" />}
      </section>
    </div>
  );
}

function MarketStatus({ status }: { status: SnapshotStatus }) {
  return <span className="market-status" data-status={status}>{snapshotNames[status]}</span>;
}

function MarketThemeStrip({ themes, onOpen }: { themes: MarketThemeSummary[]; onOpen: (themeKey?: string) => void }) {
  const active = themes.slice(0, 8);
  return (
    <section className="market-topics" aria-labelledby="market-topic-title">
      <header className="market-section-head">
        <div><h2 id="market-topic-title">市场题材热度</h2><p>行情源提供的题材排序；覆盖率按本次快照显示。</p></div>
        <button className="text-button" type="button" onClick={() => onOpen()}>全部题材<Icon name="arrow" size={16} /></button>
      </header>
      {active.length ? <div className="market-topic-list">
        {active.map((topic) => <button className="market-topic" type="button" key={topic.provider_key} onClick={() => onOpen(topic.provider_key)}>
          <span className="topic-rank mono">{String(topic.rank).padStart(2, "0")}</span>
          <span className="topic-label"><strong>{topic.name}</strong><small>覆盖 {topic.coverage_count} / {topic.member_count} 只</small></span>
          <span className="topic-stats"><b className="mono">{marketPercent(topic.pct_change)}</b><small>热度 {topic.heat_score == null ? "—" : topic.heat_score}</small></span>
        </button>)}
      </div> : <div className="market-empty">当前快照没有可用的市场题材排名。</div>}
    </section>
  );
}

function CandidateLedger({
  page, watched, search, signal, busySymbol, onSearch, onSignal, onAddWatch, onMore,
}: {
  page: MarketPage<MarketStock> | null;
  watched: WatchItem[];
  search: string;
  signal: string;
  busySymbol: string;
  onSearch: (value: string) => void;
  onSignal: (value: string) => void;
  onAddWatch: (stock: MarketStock) => void;
  onMore: () => void;
}) {
  const existing = new Set(watched.map((item) => item.symbol));
  const needle = search.trim().toLocaleLowerCase();
  const items = (page?.items ?? []).filter((item) => !needle || item.name.toLocaleLowerCase().includes(needle) || item.symbol.toLocaleLowerCase().includes(needle));
  return (
    <section className="market-candidate-panel" aria-labelledby="market-candidates">
      <header className="market-section-head candidate-head">
        <div><h2 id="market-candidates">全市场信号扫描</h2><p>按可解释信号评分排序。候选仅供研究，逐条展示触发理由。</p></div>
        <span className="candidate-count mono">{page ? page.total : "—"} 个匹配标的</span>
      </header>
      <div className="candidate-filters">
        <label className="market-search"><Icon name="search" size={17}/><span className="sr-only">搜索股票名称或代码</span><input type="search" placeholder="搜索名称或代码" value={search} onChange={(event) => onSearch(event.currentTarget.value)}/></label>
        <label><span className="sr-only">按成交信号筛选</span><select value={signal} onChange={(event) => onSignal(event.currentTarget.value)}>
          <option value="">全部信号</option>
          {Object.entries(marketSignals).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
      </div>
      {page && items.length > 0 ? <>
        <div className="candidate-table-scroll" role="region" aria-label="全市场信号与原因" tabIndex={0}>
          <table className="candidate-table">
            <thead><tr><th scope="col">排名 / 股票</th><th scope="col">收盘</th><th scope="col">涨跌</th><th scope="col">成交额</th><th scope="col">量比</th><th scope="col">换手率</th><th scope="col">信号 / 得分</th><th scope="col">供应商估算净流入</th><th scope="col">筛选理由</th><th scope="col">操作</th></tr></thead>
            <tbody>{items.map((item) => <tr key={item.symbol}>
              <th scope="row"><span className="candidate-name"><small className="mono">#{item.rank}</small><strong>{item.name}</strong><span className="mono">{item.symbol}</span>{item.sector && <span className="candidate-sector">{item.sector}</span>}</span></th>
              <td className="mono">{formatPrice(item.close)}</td>
              <td><span className={`mono ${changeTone(item.pct_change)}`}>{marketPercent(item.pct_change)}</span></td>
              <td className="mono">{marketAmount(item.amount)}</td>
              <td className="mono">{item.volume_ratio == null ? "—" : item.volume_ratio.toFixed(2) + "×"}</td>
              <td className="mono">{item.turnover_rate == null ? "—" : formatPrice(item.turnover_rate) + "%"}</td>
              <td><span className="candidate-signal" data-candidate={item.candidate} data-signal={item.signal ?? "none"}>{item.candidate ? "候选" : marketSignals[item.signal ?? "insufficient_history"]}</span><small className="candidate-score">评分 {item.signal_score == null ? "—" : item.signal_score.toFixed(2)}</small></td>
              <td><span className={`mono ${changeTone(item.estimated_net_flow_cny)}`}>{item.estimated_net_flow_cny == null ? "—" : marketSignedAmount(item.estimated_net_flow_cny)}</span><small className="candidate-score">{item.flow_source || "资金来源未提供"}{item.flow_as_of ? ` · ${item.flow_as_of}` : ""}</small></td>
              <td className="candidate-reasons">{item.reasons.length ? <details><summary>{item.reasons[0]}</summary><ul>{item.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul></details> : "暂无理由"}</td>
              <td>{existing.has(item.symbol) ? <span className="already-watched">已自选</span> : <button className="text-button watch-action" type="button" disabled={Boolean(busySymbol)} onClick={() => onAddWatch(item)}>{busySymbol === item.symbol ? "添加中…" : "加入自选"}</button>}</td>
            </tr>)}</tbody>
          </table>
        </div>
        {page.items.length < page.total && <div className="candidate-more"><button className="button secondary" type="button" onClick={onMore}>加载更多（{page.items.length} / {page.total}）</button></div>}
      </> : <div className="market-empty">{page?.status === "unavailable" ? "行情源暂无可用快照；不构造候选排名。" : search || signal ? "没有符合当前条件的标的。" : "当前快照没有候选标的。"}</div>}
    </section>
  );
}

function MarketDesk({
  stocks, onWatchChanged, onOpenThemes,
}: {
  stocks: WatchItem[];
  onWatchChanged: () => Promise<void>;
  onOpenThemes: (themeKey?: string) => void;
}) {
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [scanner, setScanner] = useState<MarketPage<MarketStock> | null>(null);
  const [signal, setSignal] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [moreLoading, setMoreLoading] = useState(false);
  const [busySymbol, setBusySymbol] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const requestKey = signal;

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ limit: "100", offset: "0" });
    if (requestKey) query.set("signal", requestKey);
    setLoading(true);
    setError("");
    Promise.allSettled([
      request<MarketOverview>("/market/overview", { signal: controller.signal }),
      request<MarketPage<MarketStock>>("/market/scanner?" + query.toString(), { signal: controller.signal }),
    ]).then(([overviewResult, scannerResult]) => {
      if (controller.signal.aborted) return;
      if (overviewResult.status === "fulfilled") setOverview(overviewResult.value);
      else setError(overviewResult.reason instanceof Error ? overviewResult.reason.message : "无法读取市场快照。");
      if (scannerResult.status === "fulfilled") setScanner(scannerResult.value);
      else setScanner(null);
      setLoading(false);
    });
    return () => controller.abort();
  }, [requestKey, revision]);

  const asyncPageState = overview?.status ?? scanner?.status;
  async function addWatch(item: MarketStock) {
    if (busySymbol) return;
    setBusySymbol(item.symbol);
    setNotice("");
    try {
      await request("/watchlist", {
        method: "POST",
        body: JSON.stringify({ symbol: item.symbol, name: item.name, sector: item.sector ?? "", note: "" }),
      });
      setNotice("已将 " + item.name + " 加入自选，可前往「自选行情」查看日线。");
      await onWatchChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "添加自选失败。");
    } finally {
      setBusySymbol("");
    }
  }

  async function loadMore() {
    if (!scanner || moreLoading) return;
    setMoreLoading(true);
    const query = new URLSearchParams({ limit: "100", offset: String(scanner.items.length) });
    if (signal) query.set("signal", signal);
    try {
      const next = await request<MarketPage<MarketStock>>("/market/scanner?" + query.toString());
      setScanner((previous) => previous ? { ...next, items: [...previous.items, ...next.items] } : next);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "加载更多候选失败。");
    } finally {
      setMoreLoading(false);
    }
  }

  const breadth = overview && overview.universe_count > 0 ? [
    { label: "上涨", value: overview.up_count, className: "breadth-up" },
    { label: "下跌", value: overview.down_count, className: "breadth-down" },
    { label: "平收", value: overview.flat_count, className: "breadth-flat" },
  ] : [];

  return (
    <>
      <div className="page-head market-page-head"><div><h1>全市场扫描</h1><p>按行情快照筛选候选并查看触发理由</p></div><button className="button secondary" type="button" disabled={loading} onClick={() => setRevision((value) => value + 1)}><Icon name="refresh" size={17}/>{loading ? "读取中…" : "重新读取快照"}</button></div>
      {error && <div className="page-error" role="alert"><span><Icon name="info" size={18}/>{error}</span><button type="button" className="button secondary" onClick={() => setRevision((value) => value + 1)}>重试</button></div>}
      {overview && <>
        <section className="market-overview-band" aria-label="全市场行情快照">
          <div className="market-overview-top">
            <div><strong><Icon name="pulse" size={18}/>中国 A 股</strong><MarketStatus status={overview.status}/></div>
            <dl><div><dt>行情日期</dt><dd>{overview.as_of ?? "—"}</dd></div><div><dt>数据来源</dt><dd>{overview.source ?? "未提供"}</dd></div><div><dt>市场覆盖</dt><dd className="mono">{overview.coverage_count.toLocaleString("zh-CN")} / {overview.universe_count.toLocaleString("zh-CN")} ({formatPrice(overview.coverage_pct)}%)</dd></div></dl>
          </div>
          <div className="market-overview-meta"><span>快照采集 {formatTimestamp(overview.captured_at)}</span><span>新鲜度期限 {formatTimestamp(overview.stale_after)}</span><span>题材来源 {overview.theme_source ?? "未提供"}</span>{overview.market_change_pct != null && <span>市场变动 <b className={changeTone(overview.market_change_pct)}>{marketPercent(overview.market_change_pct)}</b></span>}</div>
          <div className="market-breadth" aria-label="已覆盖股票的涨跌统计">
            {breadth.map((item) => <div key={item.label} className={item.className}><span>{item.label}</span><strong className="mono">{item.value.toLocaleString("zh-CN")}</strong></div>)}
            <div><span>停牌 / 缺失</span><strong className="mono">{overview.suspended_count.toLocaleString("zh-CN")} / {overview.missing_count.toLocaleString("zh-CN")}</strong></div>
          </div>
        </section>
        {overview.status === "unavailable" && <p className="market-caveat"><Icon name="info" size={16}/>当前没有全市场可用快照。题材与候选区不会用自选股或本地题材补齐市场范围。</p>}
        {overview.status === "stale" && <p className="market-caveat"><Icon name="clock" size={16}/>显示的是较早的完整快照。请核对行情日期后再使用信号。</p>}
        {overview.status === "partial" && <p className="market-caveat"><Icon name="info" size={16}/>本次市场数据覆盖不全。排名和统计只依据已覆盖部分，并显示实际覆盖分母。</p>}
        <MarketThemeStrip themes={overview.themes ?? []} onOpen={onOpenThemes}/>
      </>}
      {loading && !overview && <div className="panel page-loading" aria-busy="true">正在读取全市场快照…</div>}
      {scanner?.status === "unavailable" && <div className="market-unavailable"><h2>暂时没有全市场候选</h2><p>行情源未提供完整快照时，系统不生成排名或模拟个股。</p></div>}
      {scanner && scanner.status !== "unavailable" && <CandidateLedger page={scanner} watched={stocks} search={search} signal={signal} busySymbol={busySymbol} onSearch={setSearch} onSignal={setSignal} onAddWatch={(item) => void addWatch(item)} onMore={() => void loadMore()}/ >}
      {notice && <div className="notice" role="status"><Icon name="check" size={18}/><span>{notice}</span><button className="icon-button" type="button" aria-label="关闭提示" onClick={() => setNotice("")}><Icon name="close" size={17}/></button></div>}
    </>
  );
}

function MarketThemesDesk({
  initialThemeKey, watched, onWatchChanged, onOpenWatchlist,
}: {
  initialThemeKey: string;
  watched: WatchItem[];
  onWatchChanged: () => Promise<void>;
  onOpenWatchlist: (symbol?: string) => void;
}) {
  const [response, setResponse] = useState<MarketPage<MarketThemeSummary> | null>(null);
  const [selectedKey, setSelectedKey] = useState(initialThemeKey);
  const [members, setMembers] = useState<MarketPage<MarketStock> | null>(null);
  const [loading, setLoading] = useState(true);
  const [memberLoading, setMemberLoading] = useState(false);
  const [busySymbol, setBusySymbol] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    request<MarketPage<MarketThemeSummary>>("/market/themes?limit=50&offset=0", { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) { setResponse(value); setError(""); } })
      .catch((problem) => { if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "读取市场题材失败。"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => {
    const selected = response?.items.find((item) => item.provider_key === selectedKey) ?? response?.items[0];
    if (!selected) { setMembers(null); return; }
    if (selected.provider_key !== selectedKey) setSelectedKey(selected.provider_key);
    const controller = new AbortController();
    setMemberLoading(true);
    request<MarketPage<MarketStock & { member_rank?: number }>>("/market/themes/" + encodeURIComponent(selected.provider_key) + "/members?limit=100&offset=0", { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) { setMembers(value); setError(""); } })
      .catch((problem) => { if (!controller.signal.aborted) { setError(problem instanceof Error ? problem.message : "读取题材成分股失败。"); setMembers(null); } })
      .finally(() => { if (!controller.signal.aborted) setMemberLoading(false); });
    return () => controller.abort();
  }, [response, selectedKey]);

  const selected = response?.items.find((item) => item.provider_key === selectedKey) ?? response?.items[0];
  const watchedSymbols = new Set(watched.map((stock) => stock.symbol));

  async function addToWatch(stock: MarketStock) {
    if (busySymbol) return;
    setBusySymbol(stock.symbol);
    setNotice("");
    try {
      await request("/watchlist", { method: "POST", body: JSON.stringify({ symbol: stock.symbol, name: stock.name, sector: stock.sector ?? "", note: "" }) });
      setNotice("已将 " + stock.name + " 加入自选。");
      await onWatchChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "添加自选失败。");
    } finally { setBusySymbol(""); }
  }

  return (
    <>
      <div className="page-head"><div><h1>市场题材</h1><p>行情源公布的题材及其市场成分股</p></div><button className="button secondary" type="button" disabled={loading} onClick={() => setRevision((value) => value + 1)}><Icon name="refresh" size={17}/>{loading ? "读取中…" : "重新读取"}</button></div>
      {error && <div className="page-error" role="alert"><span><Icon name="info" size={18}/>{error}</span><button className="button secondary" type="button" onClick={() => setRevision((value) => value + 1)}>重试</button></div>}
      {response && <>
        <div className="market-meta-bar"><MarketStatus status={response.status}/><span>题材来源 <strong>{response.theme_source ?? response.source ?? "未提供"}</strong></span><span>数据日期 <strong>{response.as_of ?? "—"}</strong></span><span>覆盖题材 <strong className="mono">{response.items.length} / {response.total}</strong></span></div>
        {response.status === "unavailable" && <p className="market-caveat"><Icon name="info" size={16}/>题材行情源当前不可用，未以本地自选或人工题材代替。</p>}
        <div className="market-theme-browser">
          <section className="market-theme-index" aria-labelledby="market-theme-index-title">
            <header><h2 id="market-theme-index-title">题材排名</h2><span>{response.total} 个</span></header>
            <ul>{response.items.map((item) => <li key={item.provider_key}>
              <button type="button" aria-pressed={item.provider_key === selected?.provider_key} onClick={() => setSelectedKey(item.provider_key)}>
                <span className="mono">#{item.rank}</span><strong>{item.name}</strong><span className={`mono ${changeTone(item.pct_change)}`}>{marketPercent(item.pct_change)}</span>
              </button>
            </li>)}</ul>
          </section>
          {selected ? <section className="market-theme-detail" aria-labelledby="market-theme-name">
            <header className="market-theme-detail-head"><div><div className="theme-name-line"><span className="mono">#{selected.rank}</span><h2 id="market-theme-name">{selected.name}</h2></div><p>题材榜单来源 {response.theme_source ?? response.source ?? "—"} · 行情日期 {response.as_of ?? "—"}</p></div></header>
            <div className="theme-measures">
              <div><span>题材热度</span><strong className="mono">{selected.heat_score ?? "—"}</strong></div>
              <div><span>题材涨跌</span><strong className={`mono ${changeTone(selected.pct_change)}`}>{marketPercent(selected.pct_change)}</strong></div>
              <div><span>题材成交额</span><strong className="mono">{marketAmount(selected.reported_amount_cny ?? selected.amount)}</strong></div>
              <div><span>成分股行情覆盖</span><strong className="mono">{selected.coverage_count} / {selected.member_count}</strong></div>
            </div>
            {memberLoading && <div className="page-loading" aria-busy="true">正在读取题材成分股…</div>}
            {!memberLoading && members && <>
              <div className="market-member-provenance">个股行情日期 {members.as_of ?? response.as_of ?? "—"} · 来源 {members.source ?? response.source ?? "未提供"} · 覆盖 {members.coverage_count ?? members.items.length} / {members.universe_count ?? selected.member_count}</div>
              {members.items.length ? <div className="market-member-scroll" role="region" aria-label={selected.name + " 成分股"} tabIndex={0}><table className="market-member-table">
                <thead><tr><th scope="col">成分股</th><th scope="col">收盘</th><th scope="col">涨跌</th><th scope="col">成交额</th><th scope="col">量比</th><th scope="col">信号</th><th scope="col">选择</th></tr></thead>
                <tbody>{members.items.map((stock) => <tr key={stock.symbol}>
                  <th scope="row"><span className="candidate-name"><strong>{stock.name}</strong><span className="mono">{stock.symbol}</span><small>{stock.sector ?? stock.board ?? ""}</small></span></th>
                  <td className="mono">{formatPrice(stock.close)}</td><td className={`mono ${changeTone(stock.pct_change)}`}>{marketPercent(stock.pct_change)}</td><td className="mono">{marketAmount(stock.amount)}</td><td className="mono">{stock.volume_ratio == null ? "—" : stock.volume_ratio.toFixed(2) + "×"}</td><td>{stock.signal ? marketSignals[stock.signal] : "—"}</td>
                  <td>{watchedSymbols.has(stock.symbol) ? <button className="text-button" type="button" onClick={() => onOpenWatchlist(stock.symbol)}>查看自选</button> : <button className="text-button" type="button" disabled={Boolean(busySymbol)} onClick={() => void addToWatch(stock)}>{busySymbol === stock.symbol ? "添加中…" : "加入自选"}</button>}</td>
                </tr>)}</tbody>
              </table></div> : <div className="market-empty">题材快照暂无成分股数据。</div>}
              {members.items.some((stock) => stock.reasons.length) && <div className="market-member-reasons"><h3>信号说明</h3><p>个股筛选理由见对应行的信号字段；详细市场候选解释可在全市场扫描中查看。</p><button className="text-button" type="button" onClick={() => onOpenWatchlist()}>前往自选行情<Icon name="arrow" size={16}/></button></div>}
            </>}
          </section> : <div className="market-empty">当前没有可用题材排名。</div>}
        </div>
      </>}
      {loading && !response && <div className="panel page-loading" aria-busy="true">正在读取市场题材…</div>}
      {notice && <div className="notice" role="status"><Icon name="check" size={18}/><span>{notice}</span><button className="icon-button" type="button" aria-label="关闭提示" onClick={() => setNotice("")}><Icon name="close" size={17}/></button></div>}
    </>
  );
}

export default function Workspace() {
  const [view, setView] = useState<View>("overview");
  const [theme, setTheme] = useState<Theme>("light");
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [dashboardError, setDashboardError] = useState("");
  const [selected, setSelected] = useState("");
  const [prices, setPrices] = useState<Prices | null>(null);
  const [priceError, setPriceError] = useState("");
  const [revision, setRevision] = useState(0);
  const [modal, setModal] = useState<ModalType | null>(null);
  const [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [job, setJob] = useState<"" | "check" | "refresh">("");
  const [signingOut, setSigningOut] = useState(false);
  const [marketThemeKey, setMarketThemeKey] = useState("");
  const loadSequence = useRef(0);
  const stocks = dashboard?.watchlist ?? [];
  const stock = stocks.find((item) => item.symbol === selected);

  useEffect(() => {
    const saved = localStorage.getItem("sickle-terminal-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);

  useEffect(() => {
    function routeView() {
      const hash = window.location.hash.slice(1);
      if (hash === "workspace") return;
      setView(navigation.find(({ id }) => id === hash)?.id ?? "overview");
    }
    routeView();
    window.addEventListener("hashchange", routeView);
    return () => window.removeEventListener("hashchange", routeView);
  }, []);

  const loadDashboard = useCallback(async () => {
    const sequence = ++loadSequence.current;
    try {
      const data = await request<Dashboard>("/dashboard");
      if (loadSequence.current !== sequence) return;
      setDashboard(data);
      setDashboardError("");
      setSelected((previous) => {
        if (data.watchlist.some((item) => item.symbol === previous)) return previous;
        return data.watchlist.find((item) => item.symbol === "600519.SH")?.symbol ?? data.watchlist[0]?.symbol ?? "";
      });
    } catch (problem) {
      if (loadSequence.current === sequence) {
        setDashboardError(problem instanceof Error ? problem.message : "暂时无法加载工作台。");
      }
    }
  }, []);

  useEffect(() => { void loadDashboard(); }, [loadDashboard]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    request<Prices>(`/prices/${encodeURIComponent(selected)}?limit=150`, { signal: controller.signal })
      .then(setPrices)
      .catch((problem: unknown) => {
        if (!controller.signal.aborted) setPriceError(problem instanceof Error ? problem.message : "日线读取失败。");
      });
    return () => controller.abort();
  }, [selected, revision]);

  function choose(symbol: string) {
    if (symbol === selected) return;
    setPrices(null);
    setPriceError("");
    setSelected(symbol);
  }

  function refreshChart() {
    setPrices(null);
    setPriceError("");
    setRevision((previous) => previous + 1);
  }

  function changeView(next: View) {
    if (next === view) return;
    setView(next);
    const url = new URL(window.location.href);
    url.hash = next === "overview" ? "" : next;
    window.history.pushState(null, "", url);
    window.scrollTo({ top: 0 });
  }

  function openDecision() {
    if (!stocks.length) {
      setNotice({ text: "添加自选股后即可记录决策。" });
      return;
    }
    setModal({ kind: "decision", symbol: selected });
  }

  function openImport() {
    setModal({ kind: "import", symbol: selected });
  }

  function onSaved(text: string, symbol?: string) {
    setModal(null);
    setNotice({ text });
    if (symbol) choose(symbol);
    refreshChart();
    void loadDashboard();
  }

  async function runJob(kind: "check" | "refresh") {
    if (job) return;
    setJob(kind);
    setNotice({ text: kind === "check" ? "已启动覆盖检查…" : "已启动日线同步…" });
    try {
      const queued = await request<DataJob>(`/data/${kind}`, { method: "POST" });
      for (let count = 0; count < 100; count++) {
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
        const progress = await request<DataJob>(`/data/check/${queued.id}`);
        if (progress.status === "FAILURE" || progress.status === "REVOKED") throw new Error("任务失败。请在数据管理中重试。");
        if (progress.status !== "SUCCESS") continue;
        const result = progress.result;
        if (result?.already_running) {
          setNotice({ text: "已有同步任务正在运行。" });
        } else if (kind === "refresh" && result && result.synced_count != null) {
          const failed = result.failed_count ?? 0;
          const sampleError = result.errors?.[0];
          const errorText = sampleError ? `（${sampleError.symbol} ${sampleError.message}）` : "";
          setNotice({ text: `日线同步完成，更新 ${result.synced_count} 只，失败 ${failed} 只${errorText}`, error: failed > 0 });
        } else {
          setNotice({ text: kind === "refresh" ? "日线同步完成。" : "覆盖检查完成。" });
        }
        refreshChart();
        await loadDashboard();
        return;
      }
      throw new Error("后台任务仍在处理。稍后刷新页面可查看数据。");
    } catch (problem) {
      setNotice({ text: problem instanceof Error ? problem.message : "任务失败。", error: true });
    } finally {
      setJob("");
    }
  }

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    localStorage.setItem("sickle-terminal-theme", next);
  }

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await request<void>("/auth/logout", { method: "POST" });
      window.location.replace("/login");
    } catch (problem) {
      setNotice({ text: problem instanceof Error ? `退出登录失败。${problem.message}` : "退出登录失败，请重试。", error: true });
      setSigningOut(false);
    }
  }

  const data = dashboard?.data;
  const heading = navigation.find((item) => item.id === view)!;
  const latestDate = [data?.latest_baostock_date, data?.latest_csv_date].filter(Boolean).sort().at(-1);
  const ownHeading = view === "overview" || view === "themes" || view === "flows" || view === "research";
  const independentView = view === "paper" || ownHeading;

  return (
    <div className="shell" data-theme={theme}>
      <a className="skip-link" href="#workspace">跳到工作区</a>
      <header className="masthead">
        <div className="masthead-inner">
          <button type="button" className="brand" onClick={() => changeView("overview")} aria-label="sickle 工作台">
            <span className="brand-mark"><Icon name="brand" size={23} /></span>
            <strong>sickle</strong>
          </button>
          <nav aria-label="主导航" className="navigation">
            {navigation.map((item) => (
              <button key={item.id} type="button" aria-current={item.id === view ? "page" : undefined} onClick={() => changeView(item.id)}>
                <Icon name={item.icon} size={17}/><span>{item.name}</span>
              </button>
            ))}
          </nav>
          <div className="account-tools">
            <button className="icon-button theme-button" type="button" aria-label={theme === "dark" ? "切换浅色模式" : "切换深色模式"} title={theme === "dark" ? "切换浅色模式" : "切换深色模式"} onClick={toggleTheme}><Icon name={theme === "dark" ? "sun" : "moon"} size={18}/></button>
            <div className="account">
              <span className="account-name"><Icon name="user" size={16}/>sickle</span>
              <button className="password-button" type="button" aria-haspopup="dialog" disabled={signingOut} onClick={() => setModal({ kind: "password" })}><Icon name="key" size={17} />修改密码</button>
              <button className="icon-button logout-button" type="button" title="退出登录" aria-label="退出登录" disabled={signingOut} onClick={() => void signOut()}><Icon name="logout" size={18} /></button>
            </div>
          </div>
        </div>
      </header>
        <main className="main" id="workspace" tabIndex={-1}>
          {!ownHeading && <div className="page-head">
            <h1>{heading.name}</h1>
            {view === "data" ? <button className="button primary" type="button" onClick={openImport} disabled={!stocks.length}><Icon name="upload" size={18} />导入 CSV</button> : view !== "paper" && (
              <button className="button primary" type="button" onClick={openDecision} disabled={!stocks.length}><Icon name="plus" size={20} />记录决策</button>
            )}
          </div>}
          {view === "paper" && <PaperDesk theme={theme} />}
          {view === "overview" && <MarketDesk stocks={stocks} onWatchChanged={loadDashboard} onOpenThemes={(themeKey) => { setMarketThemeKey(themeKey ?? ""); changeView("themes"); }} />}
          {view === "themes" && <MarketThemesDesk initialThemeKey={marketThemeKey} watched={stocks} onWatchChanged={loadDashboard} onOpenWatchlist={(symbol) => { if (symbol) choose(symbol); changeView("watchlist"); void loadDashboard(); }} />}
          {view === "flows" && <FlowsDesk />}
          {view === "research" && <ResearchDesk />}
          {!independentView && dashboardError && <div className="page-error" role="alert"><span><Icon name="info" size={18}/>读取工作台失败。{dashboardError}</span><button className="button secondary" type="button" onClick={() => void loadDashboard()}>重试</button></div>}
          {!independentView && !dashboard && !dashboardError && <div className="panel page-loading" aria-busy="true">正在加载工作台…</div>}
          {dashboard && view === "watchlist" && (
            <>
              <div className="market-desk">
                <div className="market-ribbon">
                  <span className="ribbon-market"><Icon name="pulse" size={18} />中国 A 股</span>
                  <dl className="ribbon-stats">
                    <div><dt>自选</dt><dd className="mono">{stocks.length}</dd></div>
                    <div><dt>日线覆盖</dt><dd className="mono">{data ? data.baostock_count + data.csv_count : "—"} / {stocks.length}</dd></div>
                    <div><dt>真实行情截至</dt><dd className="mono">{latestDate || "—"}</dd></div>
                  </dl>
                  <button className="ribbon-link" type="button" onClick={() => changeView("data")}>查看数据状态 <Icon name="chevron" size={14}/></button>
                </div>
                <div className="trading-desk">
                  <Watchlist stocks={stocks} selected={selected} onSelect={choose} onAdd={() => setModal({ kind: "watch" })} />
                  <StockChart stock={stock} prices={prices?.symbol === selected ? prices : null} error={priceError} revision={revision} retry={refreshChart} report={openDecision} theme={theme}
                    edit={() => setModal({ kind: "watch", stock })} remove={() => {
                      if (!stock) return;
                      setModal({ kind: "confirm", title: "移出自选股", label: "移出自选", body: `将 ${stock.name} 移出自选列表。`, apply: () => request(`/watchlist/${encodeURIComponent(stock.symbol)}`, { method: "DELETE" }) });
                    }} />
                </div>
              </div>
              <div className="desk-journal"><Decisions decisions={dashboard.decisions} expanded={false} onExpand={() => changeView("decisions")} onAdd={openDecision} onDelete={() => {}} canAdd={stocks.length > 0} stocks={stocks} /></div>
            </>
          )}
          {dashboard && view === "decisions" && (
            <Decisions decisions={dashboard.decisions} expanded onExpand={() => {}} onAdd={openDecision} canAdd={stocks.length > 0} stocks={stocks}
              onDelete={(decision) => setModal({ kind: "confirm", title: "删除决策记录", body: `删除 ${decision.name || decision.symbol} 在 ${decision.decision_date} 的记录后无法恢复。`, label: "删除记录", apply: () => request(`/decisions/${decision.id}`, { method: "DELETE" }) })} />
          )}
          {data && view === "data" && <DataManager data={data} stocks={stocks} job={job} onCheck={() => void runJob("check")} onRefresh={() => void runJob("refresh")} onImport={openImport} onStock={(symbol) => { choose(symbol); changeView("watchlist"); }} />}
        </main>
      {notice && <div className={`notice ${notice.error ? "notice-error" : ""}`} role={notice.error ? "alert" : "status"}><Icon name={notice.error ? "info" : "check"} size={19} /><span>{notice.text}</span><button className="icon-button" type="button" onClick={() => setNotice(null)} aria-label="关闭提示"><Icon name="close" size={17} /></button></div>}
      {modal && <FormDialog modal={modal} stocks={stocks} onClose={() => setModal(null)} onSaved={onSaved} />}
    </div>
  );
}

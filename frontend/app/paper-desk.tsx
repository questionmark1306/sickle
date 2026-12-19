"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { changeTone, formatPrice, request, signed } from "./data";
import { Icon } from "./icons";
import styles from "./paper-desk.module.css";

const runStatus = {
  scheduled: "等待首日结算",
  active: "运行中",
  liquidating: "结束清仓中",
  completed: "已结束",
} as const;

const eventNames = {
  signal: "策略信号",
  skip: "跳过",
  buy: "模拟买入",
  sell: "模拟卖出",
  defer: "延后执行",
  holding: "继续持有",
  session: "账户记录",
} as const;

type PaperEventKind = keyof typeof eventNames;
type Theme = "dark" | "light";

interface PaperEvent {
  id: number;
  date: string;
  symbol: string | null;
  kind: PaperEventKind;
  reason: string;
  shares: number | null;
  price: number | null;
  fees: number | null;
  realized_pnl: number | null;
}

interface PaperPosition {
  symbol: string;
  shares: number;
  entry_price: number;
  entry_date: string;
  last_price: number;
  market_value: number;
  unrealized_pnl: number;
  pending_exit: string | null;
}

interface PendingEntry {
  symbol: string;
  signal_date: string;
  shares: number;
}

interface SessionBalance {
  date: string;
  equity: number;
  cash: number;
  market_value: number;
}

interface PaperRun {
  id: number;
  status: keyof typeof runStatus;
  created_at: string;
  earliest_session: string;
  next_session: string | null;
  signal_cutoff: string;
  signal_session: string | null;
  latest_session: string | null;
  sessions_elapsed: number;
  target_sessions: number;
  initial_cash: number;
  cash: number;
  equity: number;
  pnl: number;
  pnl_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
  closed_trades: number;
  winning_trades: number;
  win_rate: number | null;
  symbols: string[];
  positions: PaperPosition[];
  pending_entries?: PendingEntry[];
  pending_label?: string;
  equity_history: SessionBalance[];
  events: PaperEvent[];
}

interface PaperResponse { run: PaperRun | null }

type SnapshotStatus = "ready" | "partial" | "stale" | "unavailable";

interface MarketOverview {
  as_of: string | null;
  source: string | null;
  theme_source: string | null;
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
}

const symbolNames: Record<string, string> = {
  "600519.SH": "贵州茅台",
  "300750.SZ": "宁德时代",
  "600036.SH": "招商银行",
  "002594.SZ": "比亚迪",
};

const integer = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });

function formatPnl(value: number | null | undefined) {
  if (value == null) return "—";
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${formatPrice(Math.abs(value))}`;
}

function SymbolName({ symbol, name: suppliedName }: { symbol: string; name?: string }) {
  const name = suppliedName || symbolNames[symbol];
  return (
    <span className={styles.symbol}>
      {name && <strong>{name}</strong>}
      <span className="mono">{symbol}</span>
    </span>
  );
}

function MarketProgress({ run }: { run: PaperRun }) {
  const total = run.target_sessions;
  const complete = Math.min(run.sessions_elapsed, total);
  const next = run.status === "completed" ? null : run.next_session;
  return (
    <div className={styles.progress}>
      <div className={styles.progressHeader}>
        <span>交易日进度</span>
        <span><strong className="mono">{complete} / {total}</strong> 日</span>
      </div>
      <div className={styles.progressTrack} role="progressbar" aria-label="交易日进度" aria-valuenow={complete} aria-valuemin={0} aria-valuemax={total}>
        {Array.from({ length: total }, (_, index) => <span aria-hidden="true" key={index} data-done={index < complete} />)}
      </div>
      <span className={styles.progressDate}>
        {run.latest_session && <span>最近结算 <time className="mono" dateTime={run.latest_session}>{run.latest_session}</time></span>}
        {next && <span>下一交易日 <time className="mono" dateTime={next}>{next}</time></span>}
        {!run.latest_session && !next && <span>起算日期 <time className="mono" dateTime={run.earliest_session}>{run.earliest_session}</time></span>}
      </span>
    </div>
  );
}

function EquityChart({ history, baseline, theme }: { history: SessionBalance[]; baseline: number; theme: Theme }) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useLayoutEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    function plot(width: number, height: number) {
      if (!element || !context || width < 100 || height < 50) return;
      const dpr = Math.min(window.devicePixelRatio, 3);
      element.width = Math.round(width * dpr);
      element.height = Math.round(height * dpr);
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      const colors = getComputedStyle(element);
      const padding = 12;
      const axis = 84;
      const data = history.map(({ equity }) => equity);
      const minimum = Math.min(...data, baseline);
      const maximum = Math.max(...data, baseline);
      const margin = Math.max((maximum - minimum) * .17, baseline * .001);
      const low = minimum - margin;
      const high = maximum + margin;
      const right = width - axis;
      const bottom = height - 29;
      const x = (index: number) => data.length === 1 ? (padding + right) / 2 : padding + index * (right - padding) / (data.length - 1);
      const y = (value: number) => bottom - (value - low) * (bottom - padding) / (high - low);
      const drawRule = (price: number, primary = false) => {
        const line = Math.round(y(price)) + .5;
        context.strokeStyle = colors.getPropertyValue(primary ? "--chart-text" : "--chart-grid").trim();
        context.setLineDash(primary ? [4, 4] : []);
        context.beginPath();
        context.moveTo(padding, line);
        context.lineTo(right, line);
        context.stroke();
      };

      context.fillStyle = colors.getPropertyValue("--chart-axis").trim();
      context.fillRect(right, 0, axis, height);
      context.font = "11px Consolas, monospace";
      context.textBaseline = "middle";
      context.fillStyle = colors.getPropertyValue("--chart-text").trim();
      const baselineLabel = Math.max(17, Math.min(bottom - 8, y(baseline)));
      context.fillText("初始本金", right + 8, baselineLabel - 7, axis - 12);
      context.fillText(formatPrice(baseline), right + 8, baselineLabel + 7, axis - 12);
      context.fillText(history[0].date.slice(5), padding, bottom + 16);
      if (data.length > 1) {
        const last = history.at(-1)!.date.slice(5);
        context.fillText(last, right - context.measureText(last).width - 4, bottom + 16);
      }
      drawRule(high);
      drawRule(low);
      drawRule(baseline, true);
      context.setLineDash([]);

      context.beginPath();
      data.forEach((value, index) => (index === 0 ? context.moveTo(x(index), y(value)) : context.lineTo(x(index), y(value))));
      context.strokeStyle = colors.getPropertyValue("--accent").trim();
      context.lineWidth = 2;
      context.stroke();
      context.fillStyle = context.strokeStyle;
      context.beginPath();
      context.arc(x(data.length - 1), y(data.at(-1)!), 3.5, 0, Math.PI * 2);
      context.fill();
    }
    const observer = new ResizeObserver(([{ contentRect }]) => plot(contentRect.width, contentRect.height));
    observer.observe(element);
    return () => observer.disconnect();
  }, [history, baseline, theme]);

  return <canvas ref={canvas} className={styles.equityChart} aria-hidden="true" />;
}

function History({ run, theme }: { run: PaperRun; theme: Theme }) {
  const history = run.equity_history;
  return (
    <section className={styles.balanceHistory} aria-labelledby="paper-history">
      <div className={styles.sectionHead}><h2 id="paper-history">每日权益</h2>{history.length > 0 && <span>{history.length} 条结算</span>}</div>
      {history.length === 0 ? <p className={styles.empty}>首个交易日结算后，显示权益变化。</p> : (
        <>
          <EquityChart history={history} baseline={run.initial_cash} theme={theme} />
          <details className={styles.historyDetails}>
            <summary>查看逐日明细</summary>
            <div className={styles.tableScroll}>
              <table className={styles.table}>
                <thead><tr><th>日期</th><th>权益（元）</th><th>现金（元）</th><th>持仓市值（元）</th></tr></thead>
                <tbody>
                  {history.slice().reverse().map((record) => (
                    <tr key={record.date}><th scope="row"><time className="mono" dateTime={record.date}>{record.date}</time></th><td className="mono">{formatPrice(record.equity)}</td><td className="mono">{formatPrice(record.cash)}</td><td className="mono">{formatPrice(record.market_value)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}

function Orders({ run }: { run: PaperRun }) {
  const entries = run.pending_entries ?? [];
  const exits = run.positions.filter(({ pending_exit }) => pending_exit);
  const count = entries.length + exits.length;
  return (
    <section className={styles.paperPanel} aria-labelledby="paper-orders">
      <div className={styles.sectionHead}><h2 id="paper-orders">待执行</h2><span>{count} 笔</span></div>
      {count === 0 ? <p className={styles.empty}>{run.pending_label || "当前没有等待执行的交易。"}</p> : (
        <ul className={styles.pendingList}>
          {entries.map((entry) => <li key={`buy:${entry.symbol}`}><span className={styles.pendingType}>等待买入</span><SymbolName symbol={entry.symbol} /><span><b className="mono">{integer.format(entry.shares)}</b> 股　信号日期 <time className="mono" dateTime={entry.signal_date}>{entry.signal_date}</time></span></li>)}
          {exits.map((position) => <li key={`sell:${position.symbol}`}><span className={styles.pendingType}>等待卖出</span><SymbolName symbol={position.symbol} /><span>{position.pending_exit}</span></li>)}
        </ul>
      )}
    </section>
  );
}

function Positions({ holdings }: { holdings: PaperPosition[] }) {
  return (
    <section className={styles.paperPanel} aria-labelledby="paper-holdings">
      <div className={styles.sectionHead}><h2 id="paper-holdings">模拟持仓</h2><span>{holdings.length} 只</span></div>
      {holdings.length === 0 ? <p className={styles.empty}>当前空仓。</p> : (
        <div className={styles.tableScroll} tabIndex={0} role="region" aria-label="模拟持仓明细">
          <table className={styles.table}>
            <thead><tr><th scope="col">股票</th><th scope="col">股数</th><th scope="col">浮动盈亏（元）</th><th scope="col">买入日期</th><th scope="col">买入价</th><th scope="col">最近收盘</th><th scope="col">市值（元）</th></tr></thead>
            <tbody>{holdings.map((position) => <tr key={position.symbol}>
              <th scope="row"><SymbolName symbol={position.symbol} /></th>
              <td className="mono">{integer.format(position.shares)}</td>
              <td className={`mono ${changeTone(position.unrealized_pnl)}`}>{formatPnl(position.unrealized_pnl)}</td>
              <td><time className="mono" dateTime={position.entry_date}>{position.entry_date}</time></td>
              <td className="mono">{formatPrice(position.entry_price)}</td><td className="mono">{formatPrice(position.last_price)}</td>
              <td className="mono">{formatPrice(position.market_value)}</td>
            </tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const ledgerFilters = {
  all: "全部",
  fills: "模拟成交",
  decisions: "策略判断",
} as const;
type Filter = keyof typeof ledgerFilters;

function EventLog({ entries }: { entries: PaperEvent[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  const isFill = (entry: PaperEvent) => entry.kind === "buy" || entry.kind === "sell";
  const visible = entries.filter((entry) => filter === "all" || (filter === "fills" ? isFill(entry) : !isFill(entry) && entry.kind !== "session"));
  return (
    <section className={styles.paperPanel} aria-labelledby="paper-log">
      <div className={styles.sectionHead}>
        <h2 id="paper-log">策略与成交记录</h2>
        <label className={styles.filter}><span className="sr-only">筛选记录</span><select value={filter} onChange={(event) => setFilter(event.currentTarget.value as Filter)}>
          {(Object.entries(ledgerFilters) as [Filter, string][]).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
      </div>
      {visible.length === 0 ? <p className={styles.empty}>{entries.length ? "当前筛选下暂无记录。" : "策略处理交易日后，这里会显示信号、执行结果与理由。"}</p> : (
        <ul className={styles.eventList}>
          {visible.map((entry) => (
            <li key={entry.id} className={styles.eventRow}>
              <div className={styles.eventKey}>
                <time className="mono" dateTime={entry.date}>{entry.date}</time>
                <strong className={`${styles.eventType} ${isFill(entry) ? styles.filled : ""}`}>{eventNames[entry.kind] || entry.kind}</strong>
                {entry.symbol && <SymbolName symbol={entry.symbol} />}
              </div>
              <div className={styles.eventBody}>
                <p>{entry.reason}</p>
                {isFill(entry) && <dl className={styles.fillDetails}>
                  <div><dt>股数</dt><dd className="mono">{entry.shares == null ? "—" : integer.format(entry.shares)}</dd></div>
                  <div><dt>成交价</dt><dd className="mono">{formatPrice(entry.price)} 元</dd></div>
                  <div><dt>费用</dt><dd className="mono">{formatPrice(entry.fees)} 元</dd></div>
                  {entry.realized_pnl != null && <div><dt>本笔已实现</dt><dd className={`mono ${changeTone(entry.realized_pnl)}`}>{formatPnl(entry.realized_pnl)} 元</dd></div>}
                </dl>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Assumptions({ symbols, cutoff }: { symbols: string[]; cutoff?: string }) {
  return (
    <details className={styles.assumptions}>
      <summary>旧版固定标的模拟规则（仅历史）</summary>
      <div className={styles.assumptionBody}>
        <ul className={styles.symbolList} aria-label="策略标的">
          {symbols.map((symbol) => <li key={symbol}><SymbolName symbol={symbol} /></li>)}
        </ul>
        {cutoff && <p>首批信号行情截止 <time className="mono" dateTime={cutoff}>{cutoff}</time>。</p>}
        <p>这是迁移前的固定四只股票版本，使用历史 20 个交易日逻辑和旧 run 状态。该记录仅供只读查看。</p>
        <p>工作日 18:30 自动处理日线，20:30 再检查一次（北京时间）。旧版按收盘价高于 20 日均线、过去 20 个交易日收益为正选股，最多配置 3 只，每只含费用上限 3 万元，计划股数按 100 股取整。</p>
        <p>旧版收盘价较买入价下跌 6% 或跌破 20 日均线后，以下个可成交的交易日开盘价模拟退出。以上旧规则不属于拟议的全市场短周期策略。</p>
        <p>账户按收盘价估值。佣金按每边成交额的 0.025% 计，最低 5 元。卖出另计 0.05% 模拟印花税。模型不计滑点、分红与公司行为，不向券商提交订单。</p>
      </div>
    </details>
  );
}

function LegacyRun({ run, theme }: { run: PaperRun | null | undefined; theme: Theme }) {
  return (
    <details className={styles.legacyRun}>
      <summary>旧版模拟盘历史 <span>固定四只标的 / 20 日策略，只读记录</span></summary>
      {run === undefined ? <p className={styles.empty}>正在读取旧版历史…</p> : run === null ? <p className={styles.empty}>没有可查看的旧版 run。</p> : <div className={styles.legacyBody}>
        <p className={styles.legacyBanner}>只读兼容视图 · 旧版 run #{run.id} · {runStatus[run.status]}</p>
        <section className={styles.summary} aria-label="旧版模拟账户快照">
          <div className={styles.accountOverview}><div className={styles.accountHeading}><h2>旧版账户总权益</h2></div><div className={styles.equity}><span>¥</span><strong className="mono">{formatPrice(run.equity)}</strong></div><p className={styles.returnLine}><span>累计盈亏</span><strong className={`mono ${changeTone(run.pnl)}`}>{formatPnl(run.pnl)} 元</strong><span className={`mono ${changeTone(run.pnl_pct)}`}>{signed(run.pnl_pct)}%</span></p><MarketProgress run={run} /></div>
          <dl className={styles.metrics}><div><dt>初始本金</dt><dd className="mono">{formatPrice(run.initial_cash)} 元</dd></div><div><dt>可用现金</dt><dd className="mono">{formatPrice(run.cash)} 元</dd></div><div><dt>已实现盈亏</dt><dd className={`mono ${changeTone(run.realized_pnl)}`}>{formatPnl(run.realized_pnl)} 元</dd></div><div><dt>未实现盈亏</dt><dd className={`mono ${changeTone(run.unrealized_pnl)}`}>{formatPnl(run.unrealized_pnl)} 元</dd></div><div><dt>平仓笔数</dt><dd className="mono">{run.closed_trades}</dd></div><div><dt>平仓胜率</dt><dd className="mono">{run.win_rate == null ? "— 暂无平仓" : `${formatPrice(run.win_rate)}% (${run.winning_trades}/${run.closed_trades})`}</dd></div></dl>
        </section>
        <History run={run} theme={theme} />
        <Orders run={run} />
        <Positions holdings={run.positions} />
        <EventLog entries={run.events} />
        <Assumptions symbols={run.symbols} cutoff={run.signal_session || run.signal_cutoff} />
      </div>}
    </details>
  );
}

function MarketPolicy() {
  return (
    <section className={styles.setup}>
      <span className={styles.disabledBadge}>暂未启用</span>
      <h2>全市场短周期策略（待数据验证）</h2>
      <p>当前只展示真实全市场快照状态，不会基于单一行情快照生成回测交易。</p>
      <div className={styles.horizonChoices} aria-label="拟议持有周期"><span>1 个完整交易日</span><span>2 个完整交易日</span><span>3 个完整交易日（默认）</span></div>
      <p className={styles.tPlus}>拟议规则：信号日后下一个官方交易日开盘买入；T+1，至少完整持有一个交易日。目标持有 1–3 日；个股收盘触发 −3% 止损或 +5% 止盈后，在后续可交易日退出。单只上限 ¥30,000、最多同时持有 3 只，100 股整数倍。</p>
      <p className={styles.disclaimer}>以上是待数据与成交模型验证的设计说明，不代表已运行的策略。本页不会生成候选排名、买入或卖出记录。</p>
    </section>
  );
}

export default function PaperDesk({ theme }: { theme: Theme }) {
  const [run, setRun] = useState<PaperRun | null | undefined>();
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    inFlight.current?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    inFlight.current = controller;
    setBusy(true);
    setError("");
    try {
      const [marketResult, legacyResult] = await Promise.allSettled([
        request<MarketOverview>("/market/overview", { signal }),
        request<PaperResponse>("/paper", { signal }),
      ]);
      if (signal.aborted) return;
      if (marketResult.status === "fulfilled") setOverview(marketResult.value);
      else setError(marketResult.reason instanceof Error ? marketResult.reason.message : "无法读取全市场快照状态。");
      setRun(legacyResult.status === "fulfilled" ? legacyResult.value.run : null);
    } catch (problem) {
      if (!signal.aborted) setError(problem instanceof Error ? problem.message : "模拟盘状态暂时无法读取。");
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
        setBusy(false);
      }
    }
  }, []);
  useEffect(() => {
    void load();
    return () => inFlight.current?.abort();
  }, [load]);

  return (
    <div className={styles.desk}>
      <div className={styles.modeBar}>
        <span><Icon name="pulse" size={17} /><strong>A 股全市场模拟</strong><span className={styles.modeQualifier}>暂未启用</span></span>
        <button className={styles.refresh} type="button" onClick={() => void load()} disabled={busy}>
          <Icon name="refresh" size={16} />{busy ? "读取中…" : "刷新状态"}
        </button>
      </div>
      {error && <p className={styles.error} role="alert">读取数据状态失败。{error}</p>}
      {busy && !overview && <p className={styles.empty} aria-busy="true">正在读取全市场快照状态…</p>}
      {overview && <section className={styles.readiness} aria-labelledby="market-readiness-title">
        <div className={styles.readinessHead}><h2 id="market-readiness-title">全市场快照状态</h2><span className={styles.readinessStatus} data-status={overview.status}>{overview.status === "ready" ? "快照可用" : overview.status === "partial" ? "覆盖不完整" : overview.status === "stale" ? "快照较早" : "暂无快照"}</span></div>
        <p>可用行情快照用于观察市场状态，但尚未验证具备完整、授权且覆盖全市场的历史 OHLC 数据；全市场模拟交易因此暂未启用。</p>
        <dl><div><dt>交易日</dt><dd className="mono">{overview.as_of || "—"}</dd></div><div><dt>行情来源</dt><dd>{overview.source || "—"}</dd></div><div><dt>覆盖数量</dt><dd className="mono">{overview.coverage_count.toLocaleString("zh-CN")} / {overview.universe_count.toLocaleString("zh-CN")}（{formatPrice(overview.coverage_pct)}%）</dd></div><div><dt>快照采集</dt><dd className="mono">{overview.captured_at || "—"}</dd></div><div><dt>新鲜度期限</dt><dd className="mono">{overview.stale_after || "—"}</dd></div><div><dt>题材来源</dt><dd>{overview.theme_source || "—"}</dd></div></dl>
      </section>}
      <MarketPolicy />
      <LegacyRun run={run} theme={theme} />
    </div>
  );
}

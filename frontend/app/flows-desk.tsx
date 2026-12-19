"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { changeTone, formatVolume, request } from "./data";
import { Icon } from "./icons";
import styles from "./flows-desk.module.css";

type SnapshotStatus = "ready" | "partial" | "stale" | "unavailable";
type MarketSignal = "hot_theme_momentum" | "volume_breakout" | "volume_selloff" | "volume_surge_unconfirmed" | "normal" | "insufficient_history" | "unavailable" | "st_excluded" | "upper_limit_excluded";

interface MarketFlowStock {
  rank: number;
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
  estimated_net_flow_cny?: number | null;
  estimated_main_flow_cny?: number | null;
  estimated_flow_ratio_pct?: number | null;
  flow_source?: string | null;
  flow_as_of?: string | null;
}

interface MarketTheme {
  rank: number;
  name: string;
  provider_key: string;
  heat_score: number | null;
  pct_change: number | null;
  estimated_net_flow_cny?: number | null;
  estimated_main_flow_cny?: number | null;
  flow_source?: string | null;
  flow_as_of?: string | null;
  member_count: number;
  coverage_count: number;
}

interface MarketOverview {
  as_of: string | null;
  source: string | null;
  theme_source?: string | null;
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
  themes: MarketTheme[];
}

interface MarketPage {
  as_of: string | null;
  source: string | null;
  theme_source?: string | null;
  status: SnapshotStatus;
  universe_count?: number;
  coverage_count?: number;
  coverage_pct?: number;
  total: number;
  items: MarketFlowStock[];
}

interface LegacyFlow {
  trade_date: string;
  source: string;
  net_amount: number;
  main_net_amount: number | null;
}

interface LegacyStock {
  symbol: string;
  name: string;
  net_flow: LegacyFlow | null;
}

interface LegacySnapshot {
  as_of: string | null;
  stock_count: number;
  coverage_count: number;
  stocks: LegacyStock[];
}

type SortKey = "estimated_net_flow_cny" | "amount_ratio" | "amount" | "pct_change";

const pageSize = 100;
const signalLabels: Record<MarketSignal, string> = {
  hot_theme_momentum: "热题材动量",
  volume_breakout: "放量上行",
  volume_selloff: "放量回落",
  volume_surge_unconfirmed: "放量待确认",
  normal: "成交常态",
  insufficient_history: "历史不足",
  unavailable: "信号不可用",
  st_excluded: "ST 已排除",
  upper_limit_excluded: "涨停不可买",
};

const statusLabels: Record<SnapshotStatus, string> = {
  ready: "已更新",
  partial: "覆盖不全",
  stale: "快照较早",
  unavailable: "暂无快照",
};

function money(value: number | null | undefined) {
  return value == null ? "—" : `${formatVolume(Math.abs(value))} 元`;
}

function signedMoney(value: number | null | undefined) {
  if (value == null) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${money(value)}`;
}

function percent(value: number | null | undefined) {
  return value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function flowTone(value: number | null | undefined) {
  return value == null ? "" : changeTone(value);
}

function hasEstimate(stock: MarketFlowStock) {
  return stock.estimated_net_flow_cny != null || stock.estimated_main_flow_cny != null || stock.estimated_flow_ratio_pct != null;
}

function StockIdentity({ stock }: { stock: MarketFlowStock }) {
  return <span className={styles.identity}><strong>{stock.name}</strong><small className="mono">{stock.symbol}</small>{stock.sector && <small className={styles.sector}>{stock.sector}</small>}</span>;
}

function ThemeFlows({ themes, source }: { themes: MarketTheme[]; source: string | null }) {
  const ranked = [...themes].sort((left, right) => {
    const a = left.estimated_net_flow_cny;
    const b = right.estimated_net_flow_cny;
    if (a == null) return b == null ? left.rank - right.rank : 1;
    if (b == null) return -1;
    return b - a || left.rank - right.rank;
  });

  return (
    <section className={styles.panel} aria-labelledby="flow-themes-title">
      <header className={styles.sectionHead}>
        <div><h2 id="flow-themes-title">市场题材资金观察</h2><p>只显示供应商明确提供的题材估算字段。</p></div>
        <span className={styles.sourceBadge}>{source ? `题材源 · ${source}` : "题材源未提供"}</span>
      </header>
      {ranked.length ? <div className={styles.themeGrid}>
        {ranked.slice(0, 12).map((theme) => (
          <article className={styles.themeCard} key={theme.provider_key}>
            <div className={styles.themeTitle}><span className={styles.rank}>#{theme.rank}</span><strong>{theme.name}</strong></div>
            <div className={styles.themeStats}><span className={flowTone(theme.estimated_net_flow_cny)}>{theme.estimated_net_flow_cny == null ? "未提供估算资金" : signedMoney(theme.estimated_net_flow_cny)}</span><span className="mono">{percent(theme.pct_change)}</span></div>
            <div className={styles.themeFoot}><span>覆盖 {theme.coverage_count} / {theme.member_count} 只</span><span>{theme.flow_source ? `${theme.flow_source}${theme.flow_as_of ? ` · ${theme.flow_as_of}` : ""}` : "资金来源 —"}</span></div>
          </article>
        ))}
      </div> : <p className={styles.empty}>当前快照没有可用题材排名。</p>}
      <p className={styles.disclaimer}>题材估算资金以独立标注的资金来源为准；未提供时显示“未提供估算资金”，不会用题材成交额代替。</p>
    </section>
  );
}

function LegacyFlows({ snapshot }: { snapshot: LegacySnapshot | null }) {
  const rows = (snapshot?.stocks ?? []).flatMap((stock) => stock.net_flow ? [{ stock, flow: stock.net_flow }] : [])
    .sort((left, right) => right.flow.trade_date.localeCompare(left.flow.trade_date) || Math.abs(right.flow.net_amount) - Math.abs(left.flow.net_amount));

  return (
    <details className={styles.legacy}>
      <summary>自选 / 本地题材兼容数据 <span>旧版导入记录，仅覆盖原有自选与本地题材范围</span></summary>
      <p className={styles.disclaimer}>以下是旧版用户导入的成交分类净流入记录，口径由导入来源定义，不属于市场快照，也不代表全市场资金流。</p>
      {!snapshot ? <p className={styles.empty}>兼容数据暂时不可用。</p> : rows.length ? <div className={styles.tableScroll} role="region" aria-label="自选与本地题材兼容资金记录" tabIndex={0}>
        <table className={styles.table}>
          <thead><tr><th scope="col">股票</th><th scope="col">数据交易日</th><th scope="col">分类净流入</th><th scope="col">主力净流入</th><th scope="col">来源</th></tr></thead>
          <tbody>{rows.map(({ stock, flow }) => <tr key={`${stock.symbol}:${flow.trade_date}:${flow.source}`}>
            <th scope="row"><span className={styles.identity}><strong>{stock.name}</strong><small className="mono">{stock.symbol}</small></span></th>
            <td className="mono">{flow.trade_date}</td>
            <td className={`mono ${flowTone(flow.net_amount)}`}>{signedMoney(flow.net_amount)}</td>
            <td className={`mono ${flowTone(flow.main_net_amount)}`}>{signedMoney(flow.main_net_amount)}</td>
            <td>{flow.source}</td>
          </tr>)}</tbody>
        </table>
      </div> : <p className={styles.empty}>没有旧版导入的净流入记录。</p>}
      {snapshot && <p className={styles.legacyMeta}>旧版行情覆盖 {snapshot.coverage_count} / {snapshot.stock_count} 只 · 最新行情日 {snapshot.as_of || "—"}</p>}
    </details>
  );
}

export default function FlowsDesk() {
  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [page, setPage] = useState<MarketPage | null>(null);
  const [items, setItems] = useState<MarketFlowStock[]>([]);
  const [legacy, setLegacy] = useState<LegacySnapshot | null>(null);
  const [signal, setSignal] = useState("");
  const [search, setSearch] = useState("");
  const [estimateFilter, setEstimateFilter] = useState("all");
  const [sort, setSort] = useState<SortKey>("estimated_net_flow_cny");
  const [ascending, setAscending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ limit: String(pageSize), offset: "0" });
    if (signal) query.set("signal", signal);
    setLoading(true);
    setError("");
    setItems([]);
    setPage(null);

    Promise.allSettled([
      request<MarketOverview>("/market/overview", { signal: controller.signal }),
      request<MarketPage>(`/market/scanner?${query.toString()}`, { signal: controller.signal }),
      request<LegacySnapshot>("/flows", { signal: controller.signal }),
    ]).then(([overviewResult, pageResult, legacyResult]) => {
      if (controller.signal.aborted) return;
      if (overviewResult.status === "fulfilled") setOverview(overviewResult.value);
      if (pageResult.status === "fulfilled") {
        setPage(pageResult.value);
        setItems(pageResult.value.items);
      } else {
        setError(pageResult.reason instanceof Error ? pageResult.reason.message : "无法读取全市场资金快照。");
      }
      if (legacyResult.status === "fulfilled") setLegacy(legacyResult.value);
      setLoading(false);
    });
    return () => controller.abort();
  }, [signal, revision]);

  const visible = useMemo(() => {
    const needle = search.trim().toLocaleLowerCase();
    return items
      .filter((stock) => !needle || stock.name.toLocaleLowerCase().includes(needle) || stock.symbol.toLocaleLowerCase().includes(needle))
      .filter((stock) => estimateFilter === "all" || (estimateFilter === "with-data" ? hasEstimate(stock) : !hasEstimate(stock)))
      .sort((left, right) => {
        const a = left[sort];
        const b = right[sort];
        if (a == null) return b == null ? left.symbol.localeCompare(right.symbol) : 1;
        if (b == null) return -1;
        return (ascending ? a - b : b - a) || left.symbol.localeCompare(right.symbol);
      });
  }, [items, search, estimateFilter, sort, ascending]);

  const estimateCoverage = items.filter(hasEstimate).length;
  const status = overview?.status ?? page?.status;
  const total = page?.total ?? 0;

  const loadMore = useCallback(async () => {
    if (!page || loadingMore || items.length >= page.total) return;
    setLoadingMore(true);
    setError("");
    try {
      const query = new URLSearchParams({ limit: String(pageSize), offset: String(items.length) });
      if (signal) query.set("signal", signal);
      const result = await request<MarketPage>(`/market/scanner?${query.toString()}`);
      setItems((current) => {
        const seen = new Set(current.map((item) => item.symbol));
        return [...current, ...result.items.filter((item) => !seen.has(item.symbol))];
      });
      setPage(result);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "无法读取下一页行情。");
    } finally {
      setLoadingMore(false);
    }
  }, [page, loadingMore, items.length, signal]);

  return (
    <>
      <div className="page-head">
        <h1>资金观察</h1>
        <button className="button primary" type="button" disabled={loading} onClick={() => setRevision((value) => value + 1)}><Icon name="refresh" size={17} />{loading ? "读取中…" : "刷新快照"}</button>
      </div>
      {error && <div className="page-error" role="alert"><span><Icon name="info" size={18} />{error}</span>{!page && <button className="button secondary" type="button" onClick={() => setRevision((value) => value + 1)}>重试</button>}</div>}
      {loading && !page && <div className="panel page-loading" aria-busy="true">正在读取全市场资金快照…</div>}
      {page && <div className={styles.desk}>
        <section className={styles.ribbon} aria-label="市场快照范围">
          <strong><Icon name="pulse" size={18} />全市场资金观察</strong>
          <dl>
            <div><dt>行情源</dt><dd>{overview?.source || page.source || "—"}</dd></div>
            <div><dt>交易日</dt><dd className="mono">{overview?.as_of || page.as_of || "—"}</dd></div>
            <div><dt>快照状态</dt><dd><span className={styles.status} data-status={status || "unavailable"}>{status ? statusLabels[status] : "暂无快照"}</span></dd></div>
            <div><dt>行情覆盖</dt><dd className="mono">{overview ? `${overview.coverage_count} / ${overview.universe_count}` : "—"}</dd></div>
            <div><dt>本页估算资金字段</dt><dd className="mono">{estimateCoverage} / {items.length}</dd></div>
          </dl>
        </section>
        <p className={styles.scope}>供应商估算净流入、主力净流入和流入比例均单独显示来源与数据日。Baostock 日线只提供行情与成交额，不会据此推算资金流；字段缺失时保留为空。</p>

        <ThemeFlows themes={overview?.themes ?? []} source={overview?.theme_source ?? page.theme_source ?? null} />

        <section className={styles.panel} aria-labelledby="flow-market-stocks">
          <header className={styles.sectionHead}>
            <div><h2 id="flow-market-stocks">全市场个股资金与成交异动</h2><p>展示当前快照已载入的证券；按需继续加载，不把未载入证券计入本页资金覆盖。</p></div>
            <span className={styles.count}>已载入 <b className="mono">{items.length} / {total}</b></span>
          </header>
          <div className={styles.filters}>
            <label className={styles.search}><Icon name="search" size={17} /><span className="sr-only">搜索已载入的股票名称或代码</span><input type="search" placeholder="搜索已载入的名称或代码" value={search} onChange={(event) => setSearch(event.currentTarget.value)} /></label>
            <label><span className="sr-only">按成交异动筛选</span><select value={signal} onChange={(event) => setSignal(event.currentTarget.value)}><option value="">全部成交信号</option>{Object.entries(signalLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
            <label><span className="sr-only">按估算资金字段筛选</span><select value={estimateFilter} onChange={(event) => setEstimateFilter(event.currentTarget.value)}><option value="all">全部资金覆盖状态</option><option value="with-data">有供应商估算字段</option><option value="without-data">暂无估算字段</option></select></label>
            <label><span className="sr-only">排序依据</span><select value={sort} onChange={(event) => setSort(event.currentTarget.value as SortKey)}><option value="estimated_net_flow_cny">按估算净流入</option><option value="amount_ratio">按成交额 / 20 日均值</option><option value="amount">按成交额</option><option value="pct_change">按涨跌幅</option></select></label>
            <button className="button secondary" type="button" onClick={() => setAscending((value) => !value)} aria-label={ascending ? "改为降序" : "改为升序"}>{ascending ? "升序 ↑" : "降序 ↓"}</button>
          </div>
          {visible.length ? <>
            <div className={styles.tableScroll} role="region" aria-label="全市场个股资金与成交异动" tabIndex={0}>
              <table className={styles.table}>
                <thead><tr><th scope="col">股票 / 代码</th><th scope="col">涨跌幅</th><th scope="col">成交额</th><th scope="col">成交额 / 20 日均值</th><th scope="col">成交信号</th><th scope="col">供应商估算净流入</th><th scope="col">主力估算净流入</th><th scope="col">估算流入比例</th><th scope="col">资金来源 / 日期</th></tr></thead>
                <tbody>{visible.map((stock) => <tr key={stock.symbol}>
                  <th scope="row"><StockIdentity stock={stock} /></th>
                  <td className={`mono ${changeTone(stock.pct_change)}`}>{percent(stock.pct_change)}</td>
                  <td className="mono">{money(stock.amount)}</td>
                  <td className="mono">{stock.amount_ratio == null ? "—" : `${stock.amount_ratio.toFixed(2)}×`}{stock.average_amount_20 != null && <small className={styles.subMetric}>均值 {money(stock.average_amount_20)}</small>}</td>
                  <td><span className={styles.signal} data-signal={stock.signal || "none"}>{stock.signal ? signalLabels[stock.signal] : "—"}</span>{stock.is_stale && <small className={styles.subMetric}>行情日期 {stock.trade_date || "—"}</small>}</td>
                  <td className={`mono ${flowTone(stock.estimated_net_flow_cny)}`}>{stock.estimated_net_flow_cny == null ? "—" : signedMoney(stock.estimated_net_flow_cny)}</td>
                  <td className={`mono ${flowTone(stock.estimated_main_flow_cny)}`}>{stock.estimated_main_flow_cny == null ? "—" : signedMoney(stock.estimated_main_flow_cny)}</td>
                  <td className="mono">{stock.estimated_flow_ratio_pct == null ? "—" : percent(stock.estimated_flow_ratio_pct)}</td>
                  <td><span className={styles.sourceCell}>{stock.flow_source || "暂无资金来源"}<small className="mono">{stock.flow_as_of || "估算数据日 —"}</small></span></td>
                </tr>)}</tbody>
              </table>
            </div>
            {items.length < total && <div className={styles.more}><button className="button secondary" type="button" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? "加载中…" : `加载更多（${items.length} / ${total}）`}</button></div>}
            {search && <p className={styles.disclaimer}>名称与代码搜索仅检查已载入的 {items.length} 只证券；请加载更多以扩大搜索范围。</p>}
          </> : <p className={styles.empty}>{page.status === "unavailable" ? "行情源暂无可用快照；不会构造资金排名。" : items.length === 0 ? "当前筛选没有载入证券。" : "已载入数据中没有符合当前条件的证券。"}</p>}
          <p className={styles.disclaimer}>成交额比率和成交信号用于观察交易活跃度，不代表资金净流入。资金字段只按其标注的数据源与数据日期呈现。</p>
        </section>

        <LegacyFlows snapshot={legacy} />
      </div>}
    </>
  );
}

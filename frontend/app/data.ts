export type Source = "demo" | "csv" | "baostock" | null;

export interface WatchItem {
  symbol: string;
  name: string;
  sector: string | null;
  note: string | null;
  last_close: number | null;
  change_pct: number | null;
  last_date: string | null;
  source: Source;
}

export const actionNames = {
  watch: "观察",
  buy: "买入",
  hold: "继续持有",
  reduce: "减仓",
  sell: "卖出",
  avoid: "暂不参与",
} as const;

export type Action = keyof typeof actionNames;

export interface Decision {
  id: number;
  symbol: string;
  name: string;
  action: Action;
  thesis: string;
  decision_date: string;
  created_at: string;
  price: number | null;
}

export interface DataStatus {
  watchlist_count: number;
  csv_count: number;
  baostock_count: number;
  demo_count: number;
  missing_count: number;
  latest_date: string | null;
  latest_csv_date: string | null;
  latest_baostock_date: string | null;
  last_check_at: string | null;
  last_sync_at: string | null;
  baostock_enabled: boolean;
}

export interface Dashboard {
  watchlist: WatchItem[];
  decisions: Decision[];
  data: DataStatus;
}

export interface Bar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Prices {
  symbol: string;
  source: Source;
  bars: Bar[];
  latest_date: string | null;
}

export interface ImportResult {
  symbol: string;
  imported: number;
  latest_date: string;
  source: "csv";
}

export interface DataJob {
  id: string;
  status: "PENDING" | "STARTED" | "RETRY" | "SUCCESS" | "FAILURE" | "REVOKED";
  result?: (DataStatus & {
    synced_count?: number;
    failed_count?: number;
    skipped_count?: number;
    already_running?: boolean;
    errors?: { symbol: string; message: string }[];
  }) | null;
}

export class RequestError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
    this.name = "RequestError";
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.method && options.method !== "GET") headers.set("X-Sickle-Client", "web");
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api${path}`, { cache: "no-store", ...options, headers });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) {
      window.location.replace("/login");
      throw new Error("会话已过期，请重新登录。");
    }
    const { detail } = await response.json().catch(() => ({ detail: null }));
    const validation = Array.isArray(detail) ? detail.map((entry) => entry.msg).join("，") : null;
    throw new RequestError(response.status, typeof detail === "string" ? detail : validation || `请求失败（${response.status}）`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

const decimal = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});
const dateOnly = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });

export function formatPrice(value: number | null | undefined) {
  return value == null ? "—" : decimal.format(value);
}

export function signed(value: number) {
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}`;
}

export function formatVolume(value: number) {
  if (value >= 1e8) return `${compact.format(value / 1e8)} 亿`;
  if (value >= 1e4) return `${compact.format(value / 1e4)} 万`;
  return compact.format(value);
}

export function formatTimestamp(value: string | null) {
  return value ? dateTime.format(new Date(value)) : "—";
}

export function todayInShanghai() {
  return dateOnly.format(new Date());
}

export function changeTone(value: number | null | undefined) {
  if (!value) return "";
  return value > 0 ? "gain" : "loss";
}

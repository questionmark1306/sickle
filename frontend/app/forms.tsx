"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { actionNames, request, RequestError, todayInShanghai, type ImportResult, type WatchItem } from "./data";
import { Icon } from "./icons";

export type ModalType =
  | { kind: "watch"; stock?: WatchItem }
  | { kind: "decision"; symbol: string }
  | { kind: "import"; symbol: string }
  | { kind: "password" }
  | { kind: "fields"; title: string; label: string; fields: ReactNode; apply: (fields: FormData) => Promise<string> }
  | { kind: "confirm"; title: string; body: string; label: string; apply: () => Promise<void> };

interface FormProps {
  modal: ModalType;
  stocks: WatchItem[];
  onClose: () => void;
  onSaved: (text: string, symbol?: string) => void;
}

const csvHeader = "date,open,high,low,close,volume";

async function changePassword(fields: FormData) {
  const current = String(fields.get("current_password") ?? "");
  const next = String(fields.get("new_password") ?? "");
  const confirmation = String(fields.get("confirm_password") ?? "");
  const length = Array.from(next).length;
  if (!current) throw new Error("请输入当前密码。");
  if (length < 12 || length > 256) throw new Error("新密码须为 12–256 个字符。");
  if (next === current) throw new Error("新密码须与当前密码不同。");
  if (next !== confirmation) throw new Error("两次输入的新密码不一致。");
  try {
    await request<void>("/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password: current, new_password: next }),
    });
  } catch (problem) {
    if (problem instanceof RequestError) {
      if (problem.status === 401 || problem.status === 409) {
        window.location.replace("/login?password=expired");
        return;
      }
      if (problem.status === 429) throw new Error("尝试次数过多，请稍后重试。");
      if (problem.status === 400) throw new Error("当前密码不正确，请重试。");
    }
    throw new Error("暂时无法修改密码，请稍后重试。");
  }
  window.location.replace("/login?password=changed");
}

export default function FormDialog({ modal, stocks, onClose, onSaved }: FormProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const currentPassword = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [importSymbol, setImportSymbol] = useState(modal.kind === "import" ? modal.symbol || stocks[0]?.symbol || "" : "");
  const [fileName, setFileName] = useState("");

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    currentPassword.current?.focus();
    return () => element.close();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const value = (key: string) => String(fields.get(key) ?? "").trim();
    setBusy(true);
    setError(null);

    try {
      if (modal.kind === "password") {
        await changePassword(fields);
        return;
      }
      if (modal.kind === "watch") {
        const symbol = (modal.stock?.symbol || value("symbol")).toUpperCase();
        const name = value("name");
        if (!/^\d{6}\.(SH|SZ|BJ)$/.test(symbol)) throw new Error("请输入 6 位股票代码及交易所后缀，例如 600519.SH。");
        if (!name) throw new Error("请输入股票名称。");
        await request("/watchlist", {
          method: modal.stock ? "PUT" : "POST",
          body: JSON.stringify({ symbol, name, sector: value("sector"), note: value("note") }),
        });
        onSaved(modal.stock ? "已更新自选股" : "已添加自选股", symbol);
      }
      if (modal.kind === "decision") {
        const thesis = value("thesis");
        if (!thesis) throw new Error("请输入决策理由。");
        await request("/decisions", {
          method: "POST",
          body: JSON.stringify({
            symbol: value("symbol"),
            action: value("action"),
            decision_date: value("decision_date"),
            price: value("price") ? Number(value("price")) : null,
            thesis,
          }),
        });
        onSaved("已保存决策记录");
      }
      if (modal.kind === "import") {
        const file = fields.get("csv");
        if (!(file instanceof File) || !file.size) throw new Error("请选择 CSV 文件。");
        if (file.size > 1_000_000) throw new Error("请选择小于 1 MB 的 CSV 文件。");
        const text = await file.text();
        const symbol = value("symbol");
        const result = await request<ImportResult>("/prices/import", {
          method: "POST",
          body: JSON.stringify({ symbol, csv: text }),
        });
        onSaved(`已导入 ${result.imported} 条日线，最新交易日 ${result.latest_date}`, symbol);
      }
      if (modal.kind === "confirm") {
        await modal.apply();
        onSaved("已删除");
      }
      if (modal.kind === "fields") {
        onSaved(await modal.apply(fields));
      }
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "操作失败，请重试。");
    } finally {
      setBusy(false);
    }
  }

  const selected = stocks.find((stock) => stock.symbol === importSymbol);
  let title: string;
  let submitText = "保存";
  let content: ReactNode;

  switch (modal.kind) {
    case "watch":
      title = modal.stock ? "编辑自选股" : "添加自选股";
      submitText = modal.stock ? "保存修改" : "添加自选股";
      content = (
        <>
          <div className="form-grid">
            <label>股票代码<input name="symbol" required autoFocus={!modal.stock} readOnly={Boolean(modal.stock)} defaultValue={modal.stock?.symbol} placeholder="600519.SH" maxLength={9} autoComplete="off" /></label>
            <label>股票名称<input name="name" required autoFocus={Boolean(modal.stock)} defaultValue={modal.stock?.name} placeholder="贵州茅台" maxLength={80} autoComplete="off" /></label>
          </div>
          <p className="field-hint">使用 6 位代码及 .SH、.SZ 或 .BJ 后缀。</p>
          <label>行业 <span>选填</span><input name="sector" defaultValue={modal.stock?.sector ?? ""} maxLength={80} placeholder="如 食品饮料" /></label>
          <label>关注备注 <span>选填</span><textarea name="note" rows={3} defaultValue={modal.stock?.note ?? ""} maxLength={500} placeholder="记录需要跟踪的信息" /></label>
        </>
      );
      break;
    case "decision":
      title = "记录决策";
      submitText = "保存记录";
      content = (
        <>
          <label>股票
            <select name="symbol" defaultValue={modal.symbol || stocks[0]?.symbol} required>
              {stocks.map((stock) => <option key={stock.symbol} value={stock.symbol}>{stock.name} · {stock.symbol}</option>)}
            </select>
          </label>
          <div className="form-grid">
            <label>决策
              <select name="action" autoFocus>{Object.entries(actionNames).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
            </label>
            <label>决策日期<input type="date" name="decision_date" required defaultValue={todayInShanghai()} max={todayInShanghai()} /></label>
          </div>
          <label>参考价格（元） <span>选填</span><input name="price" type="number" min="0.0001" step="0.0001" placeholder="0.00" /></label>
          <label>决策理由<textarea name="thesis" required rows={4} maxLength={5000} placeholder="记录依据、关键假设或后续观察条件" /></label>
          <p className="field-hint">仅保存研究记录。</p>
        </>
      );
      break;
    case "import":
      title = "导入日线 CSV";
      submitText = "导入日线";
      content = (
        <>
          <label>股票
            <select name="symbol" value={importSymbol} onChange={(event) => setImportSymbol(event.currentTarget.value)} required autoFocus>
              {stocks.map((stock) => <option key={stock.symbol} value={stock.symbol}>{stock.name} · {stock.symbol}</option>)}
            </select>
          </label>
          <label className="file-field">
            <Icon name="upload" size={22} />
            <span>{fileName || "选择日线 CSV 文件"}</span>
            <input type="file" name="csv" accept=".csv,text/csv" required onChange={(event) => setFileName(event.currentTarget.files?.[0]?.name ?? "")} />
          </label>
          <div className="field-hint">
            <code className="csv-code">{csvHeader}</code>
            <p>日期格式为 YYYY-MM-DD，价格单位为元，成交量单位为股。重复交易日将更新。</p>
            {selected?.source === "demo" && <p>首次导入后将移除这只股票的示例行情。</p>}
            {selected?.source === "baostock" && <p>首次导入将用 CSV 数据替换该股票的 BaoStock 历史行情，并将其切换到手动更新。</p>}
            <a className="text-link" href={`data:text/csv;charset=utf-8,${encodeURIComponent(csvHeader + "\n")}`} download="sickle-daily-template.csv">下载表头模板</a>
          </div>
        </>
      );
      break;
    case "password":
      title = "修改密码";
      submitText = "保存新密码";
      content = (
        <>
          <label>当前密码<input ref={currentPassword} name="current_password" type="password" autoComplete="current-password" maxLength={512} required /></label>
          <label>新密码<input name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={512} aria-describedby="password-rules" required /></label>
          <label>确认新密码<input name="confirm_password" type="password" autoComplete="new-password" minLength={12} maxLength={512} required /></label>
          <p className="field-hint" id="password-rules">使用 12–256 个字符。保存后，所有设备都需要重新登录。</p>
        </>
      );
      break;
    case "confirm":
      title = modal.title;
      submitText = modal.label;
      content = <p className="confirm-body">{modal.body}</p>;
      break;
    case "fields":
      title = modal.title;
      submitText = modal.label;
      content = modal.fields;
      break;
  }

  return (
    <dialog ref={dialog} className="dialog" aria-labelledby="dialog-title" onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <form method="post" onSubmit={submit}>
        <div className="dialog-head">
          <h2 id="dialog-title">{title}</h2>
          <button disabled={busy} type="button" className="icon-button" aria-label="关闭" onClick={onClose}><Icon name="close" size={19} /></button>
        </div>
        <fieldset className="form-fields" disabled={busy}>
          <legend className="sr-only">{title}</legend>
          {content}
        </fieldset>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-footer">
          <button className="button secondary" type="button" onClick={onClose} disabled={busy}>取消</button>
          <button className={`button ${modal.kind === "confirm" ? "danger" : "primary"}`} type="submit" disabled={busy}>{busy ? "提交中…" : submitText}</button>
        </div>
      </form>
    </dialog>
  );
}

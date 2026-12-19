"use client";

import { useCallback, useEffect, useState } from "react";
import { formatPrice, request, type Source, type WatchItem } from "./data";
import FormDialog, { type ModalType } from "./forms";
import { Icon } from "./icons";
import { Delta, SourceLabel } from "./quote-fields";
import styles from "./themes-desk.module.css";

type Provenance = "curated" | "manual";

interface Member {
  symbol: string;
  name: string;
  sector: string | null;
  last_close: number | null;
  last_date: string | null;
  change_pct: number | null;
  source: Source;
  membership_source: Provenance;
  watched: boolean;
}

interface Theme {
  id: number;
  name: string;
  description: string;
  source: Provenance;
  members: Member[];
}

interface ThemesResponse { themes: Theme[] }

function field(fields: FormData, name: string) {
  return String(fields.get(name) ?? "").trim();
}

function provenanceLabel(source: Provenance, member = false) {
  if (source === "curated") return "编辑整理";
  return member ? "手动添加" : "自定义";
}

function ProvenanceLabel({ source, member = false }: { source: Provenance; member?: boolean }) {
  return <span className={styles.provenance} data-source={source}>{provenanceLabel(source, member)}</span>;
}

function ThemeForm({ theme }: { theme?: Theme }) {
  return (
    <>
      <label>题材名称<input name="name" defaultValue={theme?.name} required maxLength={80} autoFocus /></label>
      <label>题材说明 <span>选填</span><textarea name="description" defaultValue={theme?.description} rows={4} maxLength={1000} /></label>
    </>
  );
}

function MemberForm({ stocks }: { stocks: WatchItem[] }) {
  return (
    <>
      <label>股票代码<input name="symbol" list="theme-watch-symbols" autoComplete="off" placeholder="600519.SH" required maxLength={9} autoFocus /></label>
      <datalist id="theme-watch-symbols">{stocks.map((stock) => <option value={stock.symbol} key={stock.symbol}>{stock.name}</option>)}</datalist>
      <p className="field-hint">输入 6 位股票代码和交易所后缀，或从自选股建议中选择。</p>
      <label>股票名称 <span>未收录的股票必填</span><input name="name" maxLength={80} autoComplete="off" /></label>
      <label>行业 <span>选填</span><input name="sector" maxLength={80} autoComplete="off" /></label>
    </>
  );
}

function Constituents({
  theme, onAdd, onEdit, onDelete, onRemove, onWatch, onOpenChart, pendingWatch,
}: {
  theme: Theme;
  onAdd: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onRemove: (member: Member) => void;
  onWatch: (member: Member) => void;
  onOpenChart: (symbol: string) => void;
  pendingWatch: string | null;
}) {
  return (
    <section className={styles.detail} aria-labelledby="themes-detail-title">
      <header className={styles.detailHead}>
        <div className={styles.detailTitle}>
          <div><h2 id="themes-detail-title">{theme.name}</h2><ProvenanceLabel source={theme.source} /></div>
          {theme.description && <p>{theme.description}</p>}
        </div>
        <div className={styles.detailActions}>
          <button className="button secondary" type="button" onClick={onAdd}><Icon name="plus" size={17} />添加成分股</button>
          <button className="icon-button" type="button" title="编辑题材" aria-label="编辑题材" onClick={onEdit}><Icon name="pencil" size={17} /></button>
          <button className="icon-button" type="button" title="删除题材" aria-label="删除题材" onClick={onDelete}><Icon name="trash" size={17} /></button>
        </div>
      </header>
      <div className={styles.tableTitle}><h3>成分股</h3><span>{theme.members.length} 只</span></div>
      {theme.members.length > 0 ? (
        <>
          <div className={styles.tableHead} aria-hidden="true"><span>股票</span><span>收盘 / 涨跌</span><span>行情日期 / 来源</span><span>归属来源</span><span>自选与操作</span></div>
          <ul className={styles.memberList}>
            {theme.members.map((member) => (
              <li key={member.symbol} className={styles.member}>
                <div className={styles.memberName}>
                  <strong>{member.name}</strong>
                  <div><span className="mono">{member.symbol}</span>{member.sector && <span>{member.sector}</span>}</div>
                </div>
                <dl className={styles.prices}>
                  <div><dt className="sr-only">收盘</dt><dd className="mono">{formatPrice(member.last_close)}</dd></div>
                  <div><dt className="sr-only">涨跌</dt><dd><Delta value={member.change_pct} /></dd></div>
                </dl>
                <dl className={styles.quoteSource}>
                  <div><dt className="sr-only">行情日期</dt><dd>{member.last_date ? <time className="mono" dateTime={member.last_date}>{member.last_date}</time> : "—"}</dd></div>
                  <div><dt className="sr-only">行情来源</dt><dd><SourceLabel source={member.source} /></dd></div>
                </dl>
                <div className={styles.memberOrigin}><ProvenanceLabel source={member.membership_source} member /></div>
                <div className={styles.memberActions}>
                  {member.watched ? (
                    <button type="button" className="text-button" onClick={() => onOpenChart(member.symbol)} aria-label={`查看 ${member.name} 行情`}>查看行情</button>
                  ) : (
                    <button type="button" className="text-button" disabled={pendingWatch !== null} onClick={() => onWatch(member)} aria-label={`将 ${member.name} 加入自选`}>{pendingWatch === member.symbol ? "添加中…" : "加入自选"}</button>
                  )}
                  <button type="button" className="icon-button" onClick={() => onRemove(member)} title="移出成分股" aria-label={`移出成分股 ${member.name}`}><Icon name="close" size={16} /></button>
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : <p className={styles.empty}>本题材没有成分股。选择「添加成分股」开始。</p>}
    </section>
  );
}

export default function ThemesDesk({
  stocks, onWatchChanged, onOpenChart,
}: {
  stocks: WatchItem[];
  onWatchChanged: () => Promise<void>;
  onOpenChart: (symbol: string) => void;
}) {
  const [themes, setThemes] = useState<Theme[] | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modal, setModal] = useState<ModalType | null>(null);
  const [pendingWatch, setPendingWatch] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setError("");
    try {
      const result = await request<ThemesResponse>("/themes", { signal });
      if (!signal?.aborted) setThemes(result.themes);
    } catch (problem) {
      if (!signal?.aborted) setError(problem instanceof Error ? problem.message : "读取题材失败。");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const search = query.trim().toLowerCase();
  const visible = themes?.filter((theme) => theme.name.toLowerCase().includes(search)) ?? [];
  const active = visible.find((theme) => theme.id === selected) ?? visible[0];

  function openThemeForm(theme?: Theme) {
    setModal({
      kind: "fields",
      title: theme ? "编辑题材" : "新建题材",
      label: theme ? "保存修改" : "新建题材",
      fields: <ThemeForm theme={theme} />,
      apply: async (fields) => {
        const name = field(fields, "name");
        if (!name) throw new Error("请输入题材名称。");
        const saved = await request<Theme>(theme ? `/themes/${theme.id}` : "/themes", {
          method: theme ? "PUT" : "POST",
          body: JSON.stringify({ name, description: field(fields, "description") }),
        });
        setThemes((previous) => theme ? (previous ?? []).map((item) => item.id === saved.id ? saved : item) : [...(previous ?? []), saved]);
        setSelected(saved.id);
        setQuery("");
        return theme ? "已保存题材" : "已新建题材";
      },
    });
  }

  function deleteTheme(theme: Theme) {
    setModal({
      kind: "confirm",
      title: "删除题材",
      label: "删除题材",
      body: `删除「${theme.name}」将移除该题材的全部成分股归属。`,
      apply: async () => {
        await request<void>(`/themes/${theme.id}`, { method: "DELETE" });
        setThemes((previous) => (previous ?? []).filter((item) => item.id !== theme.id));
        setSelected(null);
      },
    });
  }

  function addMember(theme: Theme) {
    setModal({
      kind: "fields",
      title: "添加成分股",
      label: "添加成分股",
      fields: <MemberForm stocks={stocks} />,
      apply: async (fields) => {
        const symbol = field(fields, "symbol").toUpperCase();
        if (!/^\d{6}\.(SH|SZ|BJ)$/.test(symbol)) throw new Error("请输入 6 位股票代码和交易所后缀，例如 600519.SH。");
        if (theme.members.some((member) => member.symbol === symbol)) throw new Error("这只股票已在题材中。");
        const name = field(fields, "name");
        const sector = field(fields, "sector");
        const added = await request<Member>(`/themes/${theme.id}/members`, {
          method: "POST",
          body: JSON.stringify({ symbol, ...(name && { name }), ...(sector && { sector }) }),
        });
        setThemes((previous) => (previous ?? []).map((item) => item.id === theme.id ? { ...item, members: [...item.members, added] } : item));
        return `已添加 ${added.name}`;
      },
    });
  }

  function removeMember(theme: Theme, member: Member) {
    setModal({
      kind: "confirm",
      title: "移出成分股",
      label: "移出成分股",
      body: `将 ${member.name} 从「${theme.name}」中移出。`,
      apply: async () => {
        await request<void>(`/themes/${theme.id}/members/${encodeURIComponent(member.symbol)}`, { method: "DELETE" });
        setThemes((previous) => (previous ?? []).map((item) => item.id === theme.id ? { ...item, members: item.members.filter(({ symbol }) => symbol !== member.symbol) } : item));
      },
    });
  }

  async function addWatch(theme: Theme, member: Member) {
    if (pendingWatch) return;
    setPendingWatch(member.symbol);
    setNotice("");
    setError("");
    try {
      const saved = await request<Member>(`/themes/${theme.id}/members/${encodeURIComponent(member.symbol)}/watch`, { method: "POST" });
      setThemes((previous) => (previous ?? []).map((item) => ({
        ...item,
        members: item.members.map((stock) => stock.symbol === saved.symbol ? { ...saved, membership_source: stock.membership_source } : stock),
      })));
      setNotice(`已将 ${saved.name} 加入自选`);
      void onWatchChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "添加自选失败，请重试。");
    } finally {
      setPendingWatch(null);
    }
  }

  return (
    <>
      <div className="page-head"><h1>题材</h1><button type="button" className="button primary" onClick={() => openThemeForm()} disabled={themes === null}><Icon name="plus" size={18} />新建题材</button></div>
      {error && <div className="page-error" role="alert"><span><Icon name="info" size={18} />{error}</span>{themes === null && <button className="button secondary" type="button" onClick={() => void load()}>重试</button>}</div>}
      {themes === null && !error && <div className="panel page-loading" aria-busy="true">正在加载题材…</div>}
      {themes && (
        <div className={styles.desk}>
          <section className={styles.catalog} aria-labelledby="themes-list-title">
            <div className={styles.catalogHead}>
              <div><h2 id="themes-list-title">全部题材</h2><span className="mono">{themes.length}</span></div>
              <label className={styles.search}>
                <Icon name="search" size={17} /><span className="sr-only">搜索题材名称</span>
                <input type="search" placeholder="搜索题材" value={query} onChange={(event) => setQuery(event.currentTarget.value)} />
              </label>
            </div>
            {visible.length > 0 ? (
              <ul className={styles.groupList}>
                {visible.map((theme) => (
                  <li key={theme.id}>
                    <button type="button" className={styles.group} aria-pressed={theme.id === active?.id} onClick={() => setSelected(theme.id)}>
                      <span><strong>{theme.name}</strong><small>{provenanceLabel(theme.source)}</small></span>
                      <span className={styles.groupCount}><b className="mono">{theme.members.length}</b> 只</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className={styles.empty}>{search ? "没有匹配的题材。" : "创建题材后可在这里管理。"}</p>}
          </section>
          {active ? (
            <Constituents
              theme={active}
              onAdd={() => addMember(active)}
              onEdit={() => openThemeForm(active)}
              onDelete={() => deleteTheme(active)}
              onRemove={(member) => removeMember(active, member)}
              onWatch={(member) => void addWatch(active, member)}
              onOpenChart={onOpenChart}
              pendingWatch={pendingWatch}
            />
          ) : <div className={styles.focusEmpty}>{themes.length ? "选择题材查看成分股。" : "新建题材，按研究方向归集股票。"}</div>}
        </div>
      )}
      {notice && <div className="notice" role="status"><Icon name="check" size={18} /><span>{notice}</span><button type="button" className="icon-button" aria-label="关闭题材提示" onClick={() => setNotice("")}><Icon name="close" size={17} /></button></div>}
      {modal && <FormDialog modal={modal} stocks={stocks} onClose={() => setModal(null)} onSaved={(message) => { setModal(null); setNotice(message); }} />}
    </>
  );
}

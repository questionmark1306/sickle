import { changeTone, signed, type Source } from "./data";

const sourceLabels: Record<NonNullable<Source>, string> = {
  demo: "示例行情",
  csv: "CSV 导入",
  baostock: "BaoStock",
};

export function SourceLabel({ source }: { source: Source }) {
  return (
    <span className={`source-tag source-${source || "missing"}`}><i />{source ? sourceLabels[source] : "缺少行情"}</span>
  );
}

export function Delta({ value }: { value: number | null }) {
  return <span className={`delta mono ${changeTone(value)}`}>{value == null ? "—" : `${signed(value)}%`}</span>;
}

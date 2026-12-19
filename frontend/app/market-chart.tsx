"use client";

import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { formatPrice, formatVolume, type Bar } from "./data";

type Period = 20 | 60 | 120;
type MovingAverage = 5 | 20;
const margins = { left: 14, right: 79, top: 19, bottom: 27 };

function averageSeries(bars: Bar[], length: number) {
  let rolling = 0;
  return bars.map((bar, index) => {
    rolling += bar.close;
    if (index >= length) rolling -= bars[index - length].close;
    return index + 1 >= length ? rolling / length : null;
  });
}

function crisp(value: number) {
  return Math.round(value) + 0.5;
}

function shortDate(date: string) {
  return date.slice(5).replace("-", "/");
}

export default function MarketChart({ bars, theme }: { bars: Bar[]; theme: "dark" | "light" }) {
  const chart = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [period, setPeriod] = useState<Period>(60);
  const [active, setActive] = useState<number | null>(null);
  const [averages, setAverages] = useState<MovingAverage[]>([5, 20]);
  const visibleBars = useMemo(() => bars.slice(-period), [bars, period]);
  const moving = useMemo(() => ({
    5: averageSeries(bars, 5).slice(-period),
    20: averageSeries(bars, 20).slice(-period),
  }), [bars, period]);
  const current = visibleBars[active ?? visibleBars.length - 1];

  useLayoutEffect(() => {
    const canvas = chart.current;
    if (!canvas) return;
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const canvas = chart.current;
    const ctx = canvas?.getContext("2d");
    const { width, height } = size;
    if (!canvas || !ctx || !current || !width || !height) return;

    const dpr = Math.min(window.devicePixelRatio, 3);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const style = getComputedStyle(canvas);
    const color = (key: string) => style.getPropertyValue(key).trim();
    const grid = color("--chart-grid");
    const axis = color("--chart-text");
    const gain = color("--gain");
    const loss = color("--loss");
    const maColors = { 5: color("--ma-short"), 20: color("--ma-long") };
    const right = width - margins.right;
    const priceEnd = Math.round((height - margins.bottom) * 0.76);
    const volumeStart = priceEnd + 16;
    const volumeEnd = height - margins.bottom;
    const slot = (right - margins.left) / visibleBars.length;
    const barWidth = Math.max(1, Math.min(slot * 0.62, 13));
    const allPrices = visibleBars.flatMap(({ high, low }) => [high, low]);
    averages.forEach((length) => moving[length].forEach((point) => {
      if (point !== null) allPrices.push(point);
    }));
    const min = Math.min(...allPrices);
    const max = Math.max(...allPrices);
    const pad = (max - min || max * 0.025 || 1) * 0.1;
    const lo = min - pad;
    const hi = max + pad;
    const maxVolume = Math.max(1, ...visibleBars.map((bar) => bar.volume));
    const y = (price: number) => margins.top + (hi - price) / (hi - lo) * (priceEnd - margins.top);
    const x = (index: number) => margins.left + (index + 0.5) * slot;
    const line = (x1: number, y1: number, x2: number, y2: number) => {
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    };

    ctx.fillStyle = color("--chart-axis");
    ctx.fillRect(right, 0, margins.right, height);
    if (active !== null) {
      ctx.fillStyle = color("--chart-selected");
      ctx.fillRect(x(active) - slot / 2, 0, slot, volumeEnd);
    }
    ctx.strokeStyle = grid;
    ctx.fillStyle = axis;
    ctx.font = '11px "IBM Plex Mono", Consolas, monospace';
    ctx.textBaseline = "middle";
    const axisTextWidth = margins.right - 18;
    for (let step = 0; step <= 5; step++) {
      const price = hi - (hi - lo) * step / 5;
      const position = crisp(y(price));
      line(margins.left, position, right, position);
      ctx.fillText(formatPrice(price), right + 10, position, axisTextWidth);
    }
    line(margins.left, crisp(volumeEnd), right, crisp(volumeEnd));
    line(crisp(right), 0, crisp(right), height);
    ctx.fillText(formatVolume(maxVolume), right + 10, volumeStart + 5, axisTextWidth);

    const tickCount = Math.min(visibleBars.length, width > 520 ? 6 : 4);
    for (let i = 0; i < tickCount; i++) {
      const index = tickCount === 1 ? 0 : Math.round(i * (visibleBars.length - 1) / (tickCount - 1));
      const coordinate = x(index);
      const label = shortDate(visibleBars[index].date);
      const labelX = Math.max(margins.left, Math.min(right - ctx.measureText(label).width, coordinate - 16));
      line(crisp(coordinate), volumeEnd, crisp(coordinate), volumeEnd + 4);
      ctx.fillText(label, labelX, volumeEnd + 15);
    }

    visibleBars.forEach((bar, index) => {
      const coordinate = x(index);
      const isUp = bar.close >= bar.open;
      const yOpen = y(bar.open);
      const yClose = y(bar.close);
      ctx.strokeStyle = ctx.fillStyle = isUp ? gain : loss;
      line(crisp(coordinate), y(bar.high), crisp(coordinate), y(bar.low));
      ctx.fillRect(coordinate - barWidth / 2, Math.min(yOpen, yClose), barWidth, Math.max(1, Math.abs(yOpen - yClose)));
      ctx.globalAlpha = 0.46;
      const volumeHeight = bar.volume / maxVolume * (volumeEnd - volumeStart);
      ctx.fillRect(coordinate - barWidth / 2, volumeEnd - volumeHeight, barWidth, volumeHeight);
      ctx.globalAlpha = 1;
    });

    averages.forEach((length) => {
      ctx.strokeStyle = maColors[length];
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      let started = false;
      moving[length].forEach((value, index) => {
        if (value === null) return;
        if (started) ctx.lineTo(x(index), y(value));
        else ctx.moveTo(x(index), y(value));
        started = true;
      });
      ctx.stroke();
    });

    ctx.lineWidth = 1;
    ctx.setLineDash([3, 4]);
    const marker = y(current.close);
    ctx.strokeStyle = color("--accent");
    line(margins.left, crisp(marker), right, crisp(marker));
    if (active != null) line(crisp(x(active)), margins.top, crisp(x(active)), volumeEnd);
    ctx.setLineDash([]);
    const markerLabel = formatPrice(current.close);
    ctx.fillStyle = color("--accent-button");
    ctx.fillRect(right, marker - 10, margins.right, 20);
    ctx.fillStyle = color("--accent-ink");
    ctx.fillText(markerLabel, right + 10, marker, axisTextWidth);
  }, [size, visibleBars, moving, active, averages, current, theme]);

  function pointerPosition(event: PointerEvent<HTMLCanvasElement>) {
    if (event.pointerType === "touch" && event.type === "pointermove") return;
    const left = event.currentTarget.getBoundingClientRect().left + margins.left;
    const fraction = (event.clientX - left) / (size.width - margins.left - margins.right);
    setActive(Math.min(visibleBars.length - 1, Math.max(0, Math.floor(fraction * visibleBars.length))));
  }

  function navigateChart(event: KeyboardEvent<HTMLCanvasElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(event.key)) return;
    event.preventDefault();
    const last = visibleBars.length - 1;
    const index = active ?? last;
    if (event.key === "Escape") setActive(null);
    if (event.key === "ArrowLeft") setActive(Math.max(0, index - 1));
    if (event.key === "ArrowRight") setActive(Math.min(last, index + 1));
    if (event.key === "Home") setActive(0);
    if (event.key === "End") setActive(last);
  }

  return (
    <>
      <div className="chart-tools">
        <div className="chart-tabs" aria-label="显示区间">
          {([20, 60, 120] as const).map((value) => (
            <button key={value} type="button" aria-pressed={period === value} onClick={() => { setPeriod(value); setActive(null); }}>
              {value} 日
            </button>
          ))}
        </div>
        <div className="average-controls" aria-label="均线">
          {([5, 20] as const).map((length) => (
            <button key={length} className={`average average-${length}`} type="button" aria-pressed={averages.includes(length)} onClick={() => {
              setAverages((previous) => previous.includes(length) ? previous.filter((value) => value !== length) : [...previous, length]);
            }}>
              <span />MA{length}
            </button>
          ))}
        </div>
      </div>
      <div className="chart-readout" aria-label="所选交易日行情">
        <time dateTime={current.date}>{current.date}</time>
        <span>开 <b>{formatPrice(current.open)}</b></span><span>高 <b>{formatPrice(current.high)}</b></span>
        <span>低 <b>{formatPrice(current.low)}</b></span><span>收 <b>{formatPrice(current.close)}</b></span>
        <span>量 <b>{formatVolume(current.volume)} 股</b></span>
      </div>
      <canvas
        className="market-canvas" ref={chart} tabIndex={0} role="slider" aria-label="K 线图交易日"
        aria-valuemin={0} aria-valuemax={visibleBars.length - 1} aria-valuenow={active ?? visibleBars.length - 1}
        aria-valuetext={`${current.date}，开盘 ${formatPrice(current.open)}，最高 ${formatPrice(current.high)}，最低 ${formatPrice(current.low)}，收盘 ${formatPrice(current.close)}，成交量 ${formatVolume(current.volume)} 股`}
        onPointerMove={pointerPosition} onPointerDown={pointerPosition} onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)} onKeyDown={navigateChart}
      >
        可使用方向键选择交易日，或点选图表查看开盘、最高、最低、收盘与成交量。
      </canvas>
    </>
  );
}

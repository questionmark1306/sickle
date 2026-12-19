import type { ReactNode } from "react";

const paths: Record<string, ReactNode> = {
  brand: <><path d="M19 4c.3 7-4.5 12.3-11.5 12.3H5.2"/><path d="m10 13-5 6M19 4C14 4 9 7.3 8.4 12.2"/></>,
  grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.2"/></>,
  book: <><path d="M6 4h13v16H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z"/><path d="M8 4v16m3-11h5m-5 4h5"/></>,
  database: <><ellipse cx="12" cy="6" rx="8" ry="3.5"/><path d="M4 6v6c0 2 3.6 3.5 8 3.5s8-1.5 8-3.5V6M4 12v6c0 2 3.6 3.5 8 3.5s8-1.5 8-3.5v-6"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  chart: <><path d="M3 19V5m0 14h18"/><path d="m6 14 4-3 4 2 5-6"/></>,
  arrow: <path d="M5 12h14m-6-6 6 6-6 6"/>,
  chevron: <path d="m9 5 7 7-7 7"/>,
  moon: <path d="M20.8 14A8.8 8.8 0 0 1 10 3.2 9 9 0 1 0 20.8 14Z"/>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5"/></>,
  clock: <><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5l3 1.5"/></>,
  info: <><circle cx="12" cy="12" r="8.5"/><path d="M12 11v5m0-8h.01"/></>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  pencil: <><path d="m15 5 4 4M5 15l-1 5 5-1L20 8a1.4 1.4 0 0 0 0-2l-2-2a1.4 1.4 0 0 0-2 0Z"/></>,
  trash: <><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13m-8 4v5m4-5v5"/></>,
  upload: <><path d="M12 16V4m-5 5 5-5 5 5M4 16v4h16v-4"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M4.8 10a7.5 7.5 0 0 1 12.5-3.4L20 12M4 12l2.7 5.4A7.5 7.5 0 0 0 19.2 14"/></>,
  file: <><path d="M6 3h8l4 4v14H6Z"/><path d="M14 3v5h4m-9 4h6m-6 4h6"/></>,
  user: <><circle cx="12" cy="8" r="3.2"/><path d="M5 20v-1a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v1"/></>,
  logout: <><path d="M11 4H5v16h6M9 12h11m-4-4 4 4-4 4"/></>,
  key: <><circle cx="7.5" cy="11" r="4"/><path d="M11.5 11H21m-3.5 0v4m-3.5-4v3"/></>,
  pulse: <path d="M2 12h4l3-6 4 12 3-6h6"/>,
  tag: <><path d="M3.5 4h8l9 9-7.5 7.5-9.5-9.5V4Z"/><path d="M7.5 8h.01"/></>,
  search: <><circle cx="10.8" cy="10.8" r="6.3"/><path d="m15.5 15.5 4.5 4.5"/></>,
};

export function Icon({ name, size = 20 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

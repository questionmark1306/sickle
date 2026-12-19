export const overseasStrategies = [
  {
    name: "RSI(2)",
    source: {
      label: "Connors 与 Alvarez 著作第 9 章",
      url: "https://store.tradingmarkets.com/products/short-term-trading-strategies-that-work-a-quantified-guide-to-trading-stocks-and-etfs-downloadable-pdf",
    },
    sample: "标普 500 指数，1995–2007 年，49 次信号",
    reportedWinRate: "83.6%",
    entry: "收盘价在 200 日均线上方，且两日 RSI 低于 5。",
    exit: "收盘价回到 5 日均线上方。",
    closedTrades: 0,
  },
  {
    name: "Double 7s",
    source: {
      label: "Connors 与 Penn 的发表原文",
      url: "https://traders.com/documentation/FEEDbk_docs/2009/01/penn.html",
    },
    sample: "纳斯达克 100 指数，1995 年 1 月至 2008 年 4 月",
    reportedWinRate: "79.84%",
    entry: "收盘价在 200 日均线上方，且达到近 7 个交易日最低收盘价。",
    exit: "收盘价达到近 7 个交易日最高收盘价。",
    closedTrades: 3,
  },
] as const;


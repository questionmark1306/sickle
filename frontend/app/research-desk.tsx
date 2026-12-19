import { overseasStrategies } from "./research-data";
import styles from "./research-desk.module.css";

function Original({ source }: { source: { label: string; url: string } }) {
  return <a className={styles.original} href={source.url} target="_blank" rel="noopener noreferrer">{source.label}<span className="sr-only">（在新标签页打开）</span></a>;
}

export default function ResearchDesk() {
  return (
    <>
      <div className="page-head"><h1>策略研究</h1></div>
      <section className={styles.sheet} aria-labelledby="research-overseas">
        <header className={styles.head}>
          <h2 id="research-overseas">海外策略候选</h2>
          <p>原文胜率来自对应市场和样本，不能直接代表 A 股表现。</p>
        </header>
        <ol className={styles.candidates}>
          {overseasStrategies.map((strategy) => (
            <li className={styles.strategy} key={strategy.name}>
              <div className={styles.identity}>
                <h3>{strategy.name}</h3>
                <p>{strategy.sample}</p>
                <Original source={strategy.source} />
              </div>
              <dl className={styles.evidence}>
                <div><dt>原文所报胜率</dt><dd className={`${styles.winRate} mono`}>{strategy.reportedWinRate}</dd></div>
              </dl>
              <dl className={styles.rules}>
                <div><dt>进场</dt><dd>{strategy.entry}</dd></div>
                <div><dt>出场</dt><dd>{strategy.exit}</dd></div>
              </dl>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}

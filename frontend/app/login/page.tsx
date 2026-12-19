import type { Metadata } from "next";
import LoginForm from "./login-form";
import styles from "./login.module.css";

export const metadata: Metadata = { title: "登录 sickle" };

const candles = [
  [24, 40, 14], [28, 50, 20], [19, 36, 12], [27, 43, 11], [31, 54, 17], [39, 59, 12],
  [34, 54, 12], [41, 65, 11], [48, 72, 15], [45, 66, 10], [54, 79, 13], [63, 87, 15],
  [58, 79, 11], [64, 86, 13], [71, 94, 13], [77, 100, 12],
];

export default function LoginPage() {
  return (
    <main className={styles.page}>
      <div className={styles.marketSide}>
        <div className={styles.brand}>sickle<span>.</span></div>
        <div className={styles.art} aria-hidden="true">
          <div className={styles.plot}>
            {candles.map(([bottom, top, body], index) => (
              <div className={styles.column} key={index}>
                <span
                  className={styles.candle}
                  data-advance={index === 0 || bottom > candles[index - 1][0]}
                  style={{ bottom: `${bottom}%`, height: `${top - bottom}%` }}
                >
                  <i style={{ height: `${100 * body / (top - bottom)}%` }} />
                </span>
                <span className={styles.volume} style={{ height: `${Math.round((top - bottom) * 0.56)}%` }} />
              </div>
            ))}
          </div>
        </div>
      </div>
      <section className={styles.signIn} aria-labelledby="login-title">
        <div className={styles.signInBody}>
          <h1 id="login-title">登录工作台</h1>
          <LoginForm />
        </div>
      </section>
    </main>
  );
}

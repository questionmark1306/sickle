"use client";

import { useEffect, useState, type FormEvent } from "react";
import { request } from "../data";
import styles from "./login.module.css";

export default function LoginForm() {
  const [visible, setVisible] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [passwordStatus, setPasswordStatus] = useState<"changed" | "expired" | null>(null);

  useEffect(() => {
    const status = new URLSearchParams(window.location.search).get("password");
    if (status === "changed" || status === "expired") setPasswordStatus(status);
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const fields = new FormData(event.currentTarget);
    const password = String(fields.get("password") ?? "");
    if (Array.from(password).length > 256) {
      setError("密码长度不能超过 256 个字符。");
      return;
    }
    setPending(true);
    setError("");
    try {
      await request<void>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: String(fields.get("username")).trim(), password }),
      });
      window.location.replace("/");
    } catch (problem) {
      setError(problem instanceof Error && problem.message !== "Failed to fetch" ? problem.message : "暂时无法连接工作台，请稍后重试。");
      setPending(false);
    }
  }

  return (
    <form className={styles.form} method="post" onSubmit={signIn} aria-busy={pending}>
      {passwordStatus === "changed" && <p className={styles.passwordNotice} role="status">密码已修改，请使用新密码登录。</p>}
      {passwordStatus === "expired" && <p className={styles.passwordNotice} role="status">登录已过期，请重新登录后修改密码。</p>}
      <label htmlFor="login-username">用户名</label>
      <input id="login-username" name="username" autoComplete="username" maxLength={64} required autoCapitalize="none" spellCheck={false} />
      <label htmlFor="login-password">密码</label>
      <div className={styles.passwordField}>
        <input id="login-password" name="password" autoComplete="current-password" type={visible ? "text" : "password"} maxLength={512} required />
        <button type="button" onClick={() => setVisible(!visible)} aria-controls="login-password">
          {visible ? "隐藏密码" : "显示密码"}
        </button>
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <button type="submit" className={styles.submit} disabled={pending}>{pending ? "正在登录…" : "登录"}</button>
    </form>
  );
}

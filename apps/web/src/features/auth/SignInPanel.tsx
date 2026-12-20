"use client";

import { FormEvent } from "react";

export function SignInPanel({
  busy,
  onLogin,
}: {
  busy: string;
  onLogin: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <section className="panel signin">
      <h2>Sign in</h2>
      <form onSubmit={onLogin}>
        <label>
          Operator token
          <input name="token" type="password" autoComplete="current-password" required />
        </label>
        <button disabled={!!busy}>{busy === "login" ? "Signing in…" : "Sign in"}</button>
      </form>
    </section>
  );
}

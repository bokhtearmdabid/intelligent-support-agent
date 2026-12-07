import { useState } from "react";
import { describeError } from "../api.js";
import { useAuth } from "../useAuth.js";

export function AuthPage({ mode }) {
  const isRegister = mode === "register";
  const { login, register } = useAuth();
  const [fields, setFields] = useState({
    email: "", password: "", first_name: "", last_name: "", phone: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const bind = (name) => ({
    id: name,
    name,
    value: fields[name],
    onChange: (event) => setFields((prev) => ({ ...prev, [name]: event.target.value })),
  });

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (isRegister) await register(fields);
      else await login(fields.email, fields.password);
    } catch (err) {
      setError(describeError(err));
      setBusy(false); // সফল হলে এই component-ই সরে যায়
    }
  }

  return (
    <main className="auth">
      <h1>ShopEase Support</h1>
      <form onSubmit={submit} aria-labelledby="auth-title">
        <h2 id="auth-title">{isRegister ? "Create an account" : "Log in"}</h2>

        {error && <div role="alert" className="alert">{error}</div>}

        <label htmlFor="email">Email</label>
        <input {...bind("email")} type="email" autoComplete="email" required />

        <label htmlFor="password">Password</label>
        <input
          {...bind("password")}
          type="password"
          autoComplete={isRegister ? "new-password" : "current-password"}
          required
        />

        {isRegister && (
          <>
            <label htmlFor="first_name">First name (optional)</label>
            <input {...bind("first_name")} autoComplete="given-name" />
            <label htmlFor="last_name">Last name (optional)</label>
            <input {...bind("last_name")} autoComplete="family-name" />
            <label htmlFor="phone">Phone (optional)</label>
            <input {...bind("phone")} type="tel" autoComplete="tel" />
          </>
        )}

        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Please wait…" : isRegister ? "Create account" : "Log in"}
        </button>
      </form>

      <p className="switch">
        {isRegister ? (
          <>Already have an account? <a href="#/login">Log in</a></>
        ) : (
          <>New here? <a href="#/register">Create an account</a></>
        )}
      </p>

      {import.meta.env.DEV && !isRegister && (
        <p className="muted">Demo (dev only): rahim@example.com / Demo@12345</p>
      )}
    </main>
  );
}
import { FormEvent, ReactNode, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Notice } from "../components/common";
import { useT } from "../i18n";
import { useAuth } from "../context/AuthContext";
import { authApi } from "../services/endpoints";
import { errorMessage } from "../services/api";
import { useQuery } from "@tanstack/react-query";

function Card({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  const t = useT();
  return (
    <div>
      <h1 className="font-serif text-3xl font-bold">{t(title)}</h1>
      {subtitle && <p className="mt-2 text-ink-soft">{t(subtitle)}</p>}
      <div className="mt-6">{children}</div>
    </div>
  );
}

function Field({ id, label, ...props }: { id: string; label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const t = useT();
  return (
    <div>
      <label htmlFor={id} className="label mb-1.5 block">
        {t(label)}
      </label>
      <input id={id} className="input" {...props} />
    </div>
  );
}

function GoogleButton() {
  const t = useT();
  const { data } = useQuery({ queryKey: ["auth-providers"], queryFn: authApi.providers, staleTime: Infinity, retry: false });
  if (!data?.google) return null;
  return (
    <>
      <a href="/api/auth/google/login" className="btn-ghost mt-4 w-full">
        {t("Continue with Google")}
      </a>
      <p className="label my-4 text-center">{t("or")}</p>
    </>
  );
}

export function LoginPage() {
  const t = useT();
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const u = await login(email.trim(), password);
      const from = (location.state as { from?: string } | null)?.from;
      navigate(u.onboarded ? (from ?? "/app") : "/onboarding", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Welcome back" subtitle="Sign in to open today's edition.">
      <GoogleButton />
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Notice tone="error">{error}</Notice>}
        <Field id="email" label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field id="password" label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <button className="btn w-full" disabled={busy || !email || !password}>
          {busy ? t("Signing in…") : t("Sign in")}
        </button>
      </form>
      <div className="mt-5 flex justify-between text-sm">
        <Link to="/forgot-password" className="text-ink-soft underline-offset-4 hover:underline">
          {t("Forgot password?")}
        </Link>
        <Link to="/register" className="font-medium underline underline-offset-4">
          {t("Create an account")}
        </Link>
      </div>
    </Card>
  );
}

export function RegisterPage() {
  const t = useT();
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (form.password.length < 8) return setError(t("Password must be at least 8 characters."));
    if (form.password !== form.confirm) return setError(t("Passwords do not match."));
    setBusy(true);
    try {
      await register(form.name.trim(), form.email.trim(), form.password, form.confirm);
      navigate("/onboarding", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Start your newspaper" subtitle="Create an account and tell us what you like to read.">
      <GoogleButton />
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Notice tone="error">{error}</Notice>}
        <Field id="name" label="Name" autoComplete="name" required value={form.name} onChange={set("name")} />
        <Field id="email" label="Email" type="email" autoComplete="email" required value={form.email} onChange={set("email")} />
        <Field id="password" label="Password" type="password" autoComplete="new-password" required value={form.password} onChange={set("password")} />
        <p className="-mt-2 text-xs text-ink-mute">{t("At least 8 characters, mixing letters with numbers or symbols.")}</p>
        <Field id="confirm" label="Confirm password" type="password" autoComplete="new-password" required value={form.confirm} onChange={set("confirm")} />
        <button className="btn w-full" disabled={busy || !form.name || !form.email || !form.password}>
          {busy ? t("Creating account…") : t("Create account")}
        </button>
        <p className="text-xs text-ink-mute">
          {t("By creating an account you agree to our terms and privacy notice.")}{" "}
          <Link to="/terms" className="underline underline-offset-4">
            {t("Terms")}
          </Link>
          {" · "}
          <Link to="/privacy" className="underline underline-offset-4">
            {t("Privacy")}
          </Link>
        </p>
      </form>
      <p className="mt-5 text-sm text-ink-soft">
        {t("Already have an account?")}{" "}
        <Link to="/login" className="font-medium text-ink underline underline-offset-4">
          {t("Sign in")}
        </Link>
      </p>
    </Card>
  );
}

export function ForgotPasswordPage() {
  const t = useT();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await authApi.forgot(email.trim());
      setSent(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card title="Reset your password" subtitle="We'll email you a link if an account exists.">
      {sent ? (
        <Notice>If an account exists for that email, a reset link is on its way.</Notice>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {error && <Notice tone="error">{error}</Notice>}
          <Field id="email" label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <button className="btn w-full" disabled={!email}>
            {t("Send reset link")}
          </button>
        </form>
      )}
      <p className="mt-5 text-sm">
        <Link to="/login" className="underline underline-offset-4">
          {t("Back to sign in")}
        </Link>
      </p>
    </Card>
  );
}

export function ResetPasswordPage() {
  const t = useT();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const navigate = useNavigate();
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (pw !== confirm) return setError(t("Passwords do not match."));
    try {
      await authApi.reset({ token, password: pw, confirm_password: confirm });
      navigate("/login", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (!token) return <Notice tone="error">This reset link is missing its token. Request a new one.</Notice>;
  return (
    <Card title="Choose a new password">
      <form onSubmit={submit} className="space-y-4">
        {error && <Notice tone="error">{error}</Notice>}
        <Field id="pw" label="New password" type="password" autoComplete="new-password" required value={pw} onChange={(e) => setPw(e.target.value)} />
        <Field id="confirm" label="Confirm password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        <button className="btn w-full" disabled={!pw}>
          {t("Update password")}
        </button>
      </form>
    </Card>
  );
}

export function VerifyEmailPage() {
  const t = useT();
  const [params] = useSearchParams();
  const [state, setState] = useState<"working" | "ok" | "error">("working");
  const auth = useAuth();
  useEffect(() => {
    const token = params.get("token");
    if (!token) return setState("error");
    authApi
      .verify(token)
      .then(() => {
        setState("ok");
        auth.refreshUser?.().catch(() => undefined); // signed in on this browser: drop the reminder
      })
      .catch(() => setState("error"));
  }, [params]);
  return (
    <Card title="Email verification">
      {state === "working" && <p>{t("Verifying…")}</p>}
      {state === "ok" && <Notice>Your email is verified. Thank you!</Notice>}
      {state === "error" && <Notice tone="error">This link is invalid or has expired.</Notice>}
      <p className="mt-5 text-sm">
        <Link to="/app" className="underline underline-offset-4">
          {t("Continue to News4me")}
        </Link>
      </p>
    </Card>
  );
}

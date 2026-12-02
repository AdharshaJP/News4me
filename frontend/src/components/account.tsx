import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { authApi, userApi } from "../services/endpoints";

/** Shown until the reader proves their email address, when the server requires it. Reading is never blocked. */
export function VerifyBanner() {
  const t = useT();
  const { user, refreshUser } = useAuth();
  const [state, setState] = useState<"idle" | "sending" | "sent" | "checked">("idle");
  const [error, setError] = useState<string | null>(null);
  if (!user?.needs_verification) return null;

  async function resend() {
    setError(null);
    setState("sending");
    try {
      await authApi.resendVerification();
      setState("sent");
    } catch (err) {
      setError(errorMessage(err));
      setState("idle");
    }
  }

  return (
    <div role="status" data-testid="verify-banner" className="mb-6 border border-ink bg-paper-deep px-4 py-3 text-sm">
      <p>{t("Please verify {email} to post, vote and follow people. You can keep reading meanwhile.", { email: user.email })}</p>
      <p className="mt-2 flex flex-wrap items-center gap-4">
        <button type="button" className="font-semibold underline underline-offset-4 hover:text-accent" disabled={state === "sending"} onClick={resend}>
          {state === "sending" ? t("Sending…") : t("Send the link again")}
        </button>
        <button
          type="button"
          className="underline underline-offset-4 hover:text-accent"
          onClick={async () => {
            setState("checked");
            await refreshUser();
          }}
        >
          {t("I've verified it")}
        </button>
        {state === "sent" && <span>{t("Sent. Check your inbox and spam folder.")}</span>}
        {state === "checked" && <span>{t("Not verified yet. Open the link in the email first.")}</span>}
      </p>
      {error && (
        <p role="alert" className="mt-1 text-accent">
          {t(error)}
        </p>
      )}
    </div>
  );
}

/** Closing the account. Deliberately two steps, and the reader proves it is them. */
export function DeleteAccount() {
  const t = useT();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [proof, setProof] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const usesPassword = !user?.google_only;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await userApi.deleteAccount(usesPassword ? { password: proof } : { confirm_email: proof });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
      return;
    }
    navigate("/", { replace: true });
    await logout().catch(() => undefined); // the account is gone; this only clears what this browser remembers
  }

  return (
    <div data-testid="delete-account">
      <p className="text-sm text-ink-soft">
        {t("This removes your account, preferences, reading history, saved items and follows. Your words in discussions are erased; other people's replies stay. It cannot be undone.")}
      </p>
      <p className="mt-2 text-xs text-ink-mute">
        <Link to="/privacy" className="underline underline-offset-4 hover:text-accent">
          {t("Privacy")}
        </Link>
        {" · "}
        <Link to="/terms" className="underline underline-offset-4 hover:text-accent">
          {t("Terms")}
        </Link>
      </p>
      {!open ? (
        <button type="button" className="btn-ghost mt-4" onClick={() => setOpen(true)}>
          {t("Delete my account")}
        </button>
      ) : (
        <form onSubmit={submit} className="mt-4 max-w-sm space-y-3">
          <label className="label block" htmlFor="delete-proof">
            {usesPassword ? t("Enter your password to confirm") : t("Type your account's email address to confirm")}
          </label>
          <input id="delete-proof" className="input" type={usesPassword ? "password" : "email"} autoComplete={usesPassword ? "current-password" : "off"} value={proof} onChange={(e) => setProof(e.target.value)} />
          {error && (
            <p role="alert" className="text-sm text-accent">
              {t(error)}
            </p>
          )}
          <div className="flex gap-4">
            <button className="btn" disabled={busy || !proof}>
              {busy ? t("Deleting…") : t("Delete permanently")}
            </button>
            <button type="button" className="text-sm underline underline-offset-4" onClick={() => { setOpen(false); setProof(""); setError(null); }}>
              {t("Keep my account")}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

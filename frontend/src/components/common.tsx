import { AlertTriangle, Loader2 } from "lucide-react";
import { ReactNode, useState } from "react";
import { useT } from "../i18n";

export function Spinner({ label = "Loading" }: { label?: string }) {
  const t = useT();
  return (
    <div role="status" className="flex items-center justify-center gap-2 py-16 text-ink-mute">
      <Loader2 className="h-5 w-5 animate-spin" aria-hidden />
      <span className="label">{t(label)}</span>
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error"; children: ReactNode }) {
  const t = useT();
  const styles = {
    info: "border-rule bg-paper-deep text-ink-soft",
    warn: "border-accent/40 bg-accent-tint text-ink",
    error: "border-accent bg-accent-tint text-accent-dark",
  }[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`flex items-start gap-3 border px-4 py-3 text-sm ${styles}`}>
      {tone !== "info" && <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
      <div>{typeof children === "string" ? t(children) : children}</div>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const t = useT();
  return (
    <div className="mx-auto max-w-reading py-16 text-center">
      <h2 className="font-serif text-2xl font-bold">{t("We hit a snag")}</h2>
      <p className="mt-2 text-ink-soft">{t(message)}</p>
      {onRetry && (
        <button className="btn mt-6" onClick={onRetry}>
          {t("Try again")}
        </button>
      )}
    </div>
  );
}

/** Lazy-loaded image that quietly disappears if the source is missing or broken. */
export function ArticleImage({ src, alt = "", className = "", ratio = "aspect-[16/9]" }: { src: string | null; alt?: string; className?: string; ratio?: string }) {
  const [failed, setFailed] = useState(false);
  if (!src || failed) return null;
  return (
    <div className={`news-image ${ratio} overflow-hidden bg-paper-deep ${className}`}>
      <img src={src} alt={alt} loading="lazy" decoding="async" onError={() => setFailed(true)} className="h-full w-full object-cover" />
    </div>
  );
}

export function PageHeading({ kicker, title, children }: { kicker?: string; title: string; children?: ReactNode }) {
  const t = useT();
  return (
    <header className="mb-8 border-b border-ink pb-5">
      {kicker && <p className="label mb-2">{t(kicker)}</p>}
      <h1 className="font-serif text-4xl font-bold leading-tight sm:text-5xl">{t(title)}</h1>
      {children && <p className="mt-3 max-w-2xl text-ink-soft">{typeof children === "string" ? t(children) : children}</p>}
    </header>
  );
}

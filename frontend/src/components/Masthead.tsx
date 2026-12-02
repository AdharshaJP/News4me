import { ReactNode } from "react";
import { useT } from "../i18n";
import { editionNumber } from "../utils/format";

/** A small crosshair, like the registration marks printers use to line up the colours on a proof. Decorative only. */
function RegMark({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden className={`h-5 w-5 shrink-0 text-accent ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
      <circle cx="12" cy="12" r="5.5" />
      <path d="M12 1v22M1 12h22" />
    </svg>
  );
}

interface Props {
  /** ISO date of the edition; sets the volume and number printed above the title. */
  date: string;
  kicker?: string;
  forName?: string;
  stamp?: string;
  large?: boolean;
  children?: ReactNode;
}

/** The front of the paper: edition line, wordmark between registration marks, a thick-and-thin rule, and an edition stamp. */
export function Masthead({ date, kicker, forName, stamp, large, children }: Props) {
  const t = useT();
  const { volume, number } = editionNumber(date);
  return (
    <header className="text-center" data-testid="masthead">
      <div className="label flex items-center justify-between gap-3">
        <span data-testid="edition-number">
          {t("Vol. {volume} · No. {number}", { volume, number })}
        </span>
        {kicker && <span className="hidden sm:inline">{kicker}</span>}
        <span>{forName ? t("Printed for {name}", { name: forName }) : t("Printed daily")}</span>
      </div>

      <div className="relative mt-4 flex items-center justify-center gap-3 sm:gap-7">
        <RegMark className="hidden sm:block" />
        <h1 className={`font-serif font-black leading-none tracking-masthead ${large ? "text-6xl sm:text-8xl" : "text-5xl sm:text-7xl"}`}>
          NEWS<span className="text-accent">4</span>ME
        </h1>
        <RegMark className="hidden sm:block" />
        {stamp && (
          <span className="stamp mt-2 hidden sm:absolute sm:right-0 sm:top-1/2 sm:-mt-4 sm:inline-block" data-testid="edition-stamp">
            {stamp}
          </span>
        )}
      </div>
      {stamp && (
        <p className="mt-3 sm:hidden">
          <span className="stamp">{stamp}</span>
        </p>
      )}

      <div className="rule-heavy mt-5" />
      {children}
    </header>
  );
}

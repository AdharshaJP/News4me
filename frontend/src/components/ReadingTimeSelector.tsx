import { useT } from "../i18n";
import type { ReadingBudget } from "../types";

const OPTIONS: ReadingBudget[] = [2, 5, 10, 20];

export function ReadingTimeSelector({ value, onChange, disabled }: { value: number; onChange: (b: ReadingBudget) => void; disabled?: boolean }) {
  const t = useT();
  return (
    <div className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center sm:gap-5">
      <span className="label">{t("How much time do you have?")}</span>
      <div role="radiogroup" aria-label={t("Reading time")} className="inline-flex border border-ink">
        {OPTIONS.map((m) => (
          <button
            key={m}
            role="radio"
            aria-checked={value === m}
            disabled={disabled}
            onClick={() => onChange(m)}
            className={`px-4 py-2 font-sans text-xs font-semibold tracking-label transition sm:px-5 ${
              value === m ? "bg-ink text-paper" : "bg-transparent text-ink hover:bg-paper-deep"
            } ${m !== OPTIONS[0] ? "border-l border-ink" : ""}`}
          >
            {t("{n} MIN", { n: m })}
          </button>
        ))}
      </div>
    </div>
  );
}

import { Check } from "lucide-react";
import { useT } from "../i18n";

export function TopicPicker({ topics, selected, onToggle }: { topics: string[]; selected: string[]; onToggle: (t: string) => void }) {
  const tr = useT();
  return (
    <div role="group" aria-label={tr("Topics")} className="flex flex-wrap gap-2.5">
      {topics.map((t) => {
        const on = selected.includes(t);
        return (
          <button
            key={t}
            type="button"
            aria-pressed={on}
            onClick={() => onToggle(t)}
            className={`inline-flex items-center gap-1.5 border px-4 py-2 font-sans text-sm transition ${
              on ? "border-ink bg-ink text-paper" : "border-rule bg-surface text-ink hover:border-ink"
            }`}
          >
            {on && <Check className="h-3.5 w-3.5" aria-hidden />}
            {tr(t)}
          </button>
        );
      })}
    </div>
  );
}

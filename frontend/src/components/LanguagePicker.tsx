import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../services/api";
import { userApi } from "../services/endpoints";
import type { Language } from "../types";
import { LANGUAGES } from "../utils/language";
import { useT } from "../i18n";
import { Notice } from "./common";

/** The reader's language: the whole interface, headlines and summaries. */
export function LanguagePicker() {
  const { user, setUser } = useAuth();
  const t = useT();
  const qc = useQueryClient();
  const change = useMutation({
    mutationFn: (language: Language) => userApi.setLanguage(language),
    onSuccess: (u) => {
      setUser(u);
      // Editions are not rebuilt; they are simply shown again in the new language.
      qc.invalidateQueries(); // headlines, summaries and lists all change language
    },
  });
  const current = user?.language ?? "en";

  return (
    <div>
      <div role="radiogroup" aria-label={t("Language")} className="grid gap-3 sm:grid-cols-3">
        {LANGUAGES.map((l) => {
          const selected = current === l.id;
          return (
            <button
              key={l.id}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={change.isPending}
              onClick={() => !selected && change.mutate(l.id)}
              className={`relative flex flex-col items-start gap-0.5 border p-3 text-left transition ${selected ? "border-2 border-accent" : "border-rule hover:border-ink"}`}
            >
              <span lang={l.id} className="font-serif text-xl font-bold">
                {l.native}
              </span>
              <span className="text-xs text-ink-mute">{l.english}</span>
              {selected && <Check className="absolute right-2 top-2 h-4 w-4 text-accent" aria-hidden />}
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-xs text-ink-mute">
        {t("The whole interface, headlines and summaries are shown in this language. Translations are made from the checked English text, the publisher's original headline appears when you hover over it, and every story still links to the original. If a translation isn't available, you'll see English with a note.")}
      </p>
      {change.isError && (
        <div className="mt-3">
          <Notice tone="error">{t(errorMessage(change.error))}</Notice>
        </div>
      )}
    </div>
  );
}

import { useAuth } from "../context/AuthContext";
import { useGuestLanguage, useLanguage, useT } from "../i18n";
import type { Language } from "../types";
import { LANGUAGES } from "../utils/language";

/** A small language chooser for signed-out pages. Signed-in readers use Settings, which saves to their account. */
export function LanguageSwitch() {
  const { user } = useAuth();
  const language = useLanguage();
  const setGuest = useGuestLanguage();
  const t = useT();
  if (user) return null;
  return (
    <label className="inline-flex items-center gap-2 text-ink-soft">
      <span className="sr-only">{t("Language")}</span>
      <select aria-label={t("Language")} className="border border-rule bg-surface px-2 py-1 text-sm text-ink" value={language} onChange={(e) => setGuest(e.target.value as Language)}>
        {LANGUAGES.map((l) => (
          <option key={l.id} value={l.id} lang={l.id}>
            {l.native}
          </option>
        ))}
      </select>
    </label>
  );
}

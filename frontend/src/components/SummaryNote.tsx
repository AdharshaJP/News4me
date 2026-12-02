import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import type { Edition, Story } from "../types";
import { languageName, summaryLabel } from "../utils/language";
import { Notice } from "./common";

/** The label under every summary: language, and publisher text / AI-written / AI-translated. */
export function SummaryNote({ story }: { story: Story }) {
  const { user } = useAuth();
  const t = useT();
  return (
    <p className="mt-1.5 text-[0.6875rem] text-ink-mute" data-testid="summary-note">
      {summaryLabel({
        language: story.summary_language,
        source: story.summary_source,
        translatedBy: story.translated_by,
        failed: story.translation_failed,
        requested: user?.language,
        t,
      })}
    </p>
  );
}

/** A summary paragraph tagged with its language (for correct fonts and line height), plus its label. */
export function Summary({ story, className }: { story: Story; className: string }) {
  if (!story.summary) return null;
  return (
    <>
      <p lang={story.summary_language ?? "en"} className={className}>
        {story.summary}
      </p>
      <SummaryNote story={story} />
    </>
  );
}

/** Shown once per edition when the reader asked for Tamil/Hindi but some cards fell back to English. */
export function TranslationNotice({ edition }: { edition: Edition }) {
  const t = useT();
  const status = edition.translation_status;
  if (!edition.language || edition.language === "en" || (status !== "partial" && status !== "unavailable")) return null;
  const name = t(languageName(edition.language));
  return (
    <div className="mb-8" data-testid="translation-notice">
      <Notice tone="info">
        {status === "unavailable"
          ? t("The {name} translation isn't available right now, so summaries are shown in English. The original publishers' links are unchanged.", { name })
          : t("Some summaries are shown in English because their {name} translation isn't available right now.", { name })}
      </Notice>
    </div>
  );
}

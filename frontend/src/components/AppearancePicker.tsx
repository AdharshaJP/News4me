import { Check } from "lucide-react";
import { useAppearance } from "../context/AppearanceContext";
import { useT } from "../i18n";
import type { Appearance } from "../types";

export const THEME_INFO: { id: Appearance["theme"]; name: string; blurb: string }[] = [
  { id: "classic", name: "Letterpress", blurb: "Ink-blue type, vermilion stamp, unbleached paper" },
  { id: "evening", name: "Night Press", blurb: "A dark proof, easy on the eyes" },
  { id: "sepia", name: "Sepia Press", blurb: "Aged paper, brown ink" },
  { id: "modern", name: "Clean Press", blurb: "Bright white, one clean typeface" },
  { id: "contrast", name: "High Contrast", blurb: "Maximum legibility" },
];

export const LAYOUT_INFO: { id: Appearance["layout"]; name: string; blurb: string }[] = [
  { id: "broadsheet", name: "Broadsheet", blurb: "Classic multi-column front page" },
  { id: "magazine", name: "Magazine", blurb: "Big pictures, two-column flow" },
  { id: "compact", name: "Compact", blurb: "Text-first, no images, dense" },
  { id: "reader", name: "Reader", blurb: "One calm column, top to bottom" },
];

const SIZES: Appearance["text_size"][] = ["small", "medium", "large"];
const SIZE_PX = [13, 17, 22];

/** Tiny wireframe so each layout is recognisable before you pick it. */
function LayoutSketch({ id }: { id: Appearance["layout"] }) {
  const bar = "bg-ink/70";
  const box = "bg-ink/15";
  return (
    <div aria-hidden className="flex h-16 w-full flex-col gap-1 border border-rule bg-paper p-1.5">
      <div className={`h-1 w-1/2 self-center ${bar}`} />
      {id === "broadsheet" && (
        <>
          <div className="flex flex-1 gap-1">
            <div className={`flex-[3] ${box}`} />
            <div className="flex-[2] space-y-1">
              <div className={`h-1 ${bar}`} />
              <div className={`h-1 w-3/4 ${bar}`} />
            </div>
          </div>
          <div className="flex h-3 gap-1">
            {[0, 1, 2].map((i) => (
              <div key={i} className={`flex-1 ${box}`} />
            ))}
          </div>
        </>
      )}
      {id === "magazine" && (
        <>
          <div className={`flex-[2] ${box}`} />
          <div className="flex h-4 gap-1">
            {[0, 1].map((i) => (
              <div key={i} className={`flex-1 ${box}`} />
            ))}
          </div>
        </>
      )}
      {id === "compact" && (
        <div className="flex flex-1 flex-col justify-around">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className={`h-0.5 ${bar}`} />
          ))}
        </div>
      )}
      {id === "reader" && (
        <div className="mx-auto flex w-1/2 flex-1 flex-col gap-1">
          <div className={`flex-[2] ${box}`} />
          <div className={`h-1 ${bar}`} />
          <div className={`h-1 ${bar}`} />
        </div>
      )}
    </div>
  );
}

function Card({ selected, onClick, title, blurb, children }: { selected: boolean; onClick: () => void; title: string; blurb: string; children: React.ReactNode }) {
  const t = useT();
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onClick}
      className={`relative flex flex-col gap-2 border p-2.5 text-left transition ${selected ? "border-2 border-accent" : "border-rule hover:border-ink"}`}
    >
      {children}
      <span className="font-sans text-sm font-semibold">{t(title)}</span>
      <span className="text-xs text-ink-mute">{t(blurb)}</span>
      {selected && <Check className="absolute right-2 top-2 h-4 w-4 text-accent" aria-hidden />}
    </button>
  );
}

/** Full picker used in Settings: live previews of every theme and layout. */
export function AppearancePicker() {
  const { appearance, update, reset } = useAppearance();
  const t = useT();
  return (
    <div className="space-y-10">
      <section>
        <h3 className="section-title mb-3">{t("Theme")}</h3>
        <div role="radiogroup" aria-label={t("Theme")} className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {THEME_INFO.map((n) => (
            <Card key={n.id} selected={appearance.theme === n.id} onClick={() => update({ theme: n.id })} title={n.name} blurb={n.blurb}>
              {/* data-theme scopes the CSS variables, so this swatch previews the real theme */}
              <div data-theme={n.id} aria-hidden className="border border-rule bg-paper p-2">
                <div className="font-serif text-sm font-black tracking-wide text-ink">
                  NEWS<span className="text-accent">4</span>ME
                </div>
                <div className="mt-1.5 h-1 w-full bg-ink" />
                <div className="mt-1 h-1 w-2/3 bg-ink-mute" />
                <div className="mt-1.5 h-3 w-8 bg-accent" />
              </div>
            </Card>
          ))}
        </div>
      </section>

      <section>
        <h3 className="section-title mb-3">{t("Front-page layout")}</h3>
        <div role="radiogroup" aria-label={t("Layout")} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {LAYOUT_INFO.map((l) => (
            <Card key={l.id} selected={appearance.layout === l.id} onClick={() => update({ layout: l.id })} title={l.name} blurb={l.blurb}>
              <LayoutSketch id={l.id} />
            </Card>
          ))}
        </div>
      </section>

      <section>
        <h3 className="section-title mb-3">{t("Text size")}</h3>
        <div role="radiogroup" aria-label={t("Text size")} className="inline-flex border border-ink">
          {SIZES.map((s, i) => (
            <button
              key={s}
              role="radio"
              aria-checked={appearance.text_size === s}
              aria-label={t("{size} text", { size: t(s) })}
              onClick={() => update({ text_size: s })}
              className={`px-6 py-2 font-serif ${i > 0 ? "border-l border-ink" : ""} ${appearance.text_size === s ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}
              style={{ fontSize: SIZE_PX[i] }}
            >
              A
            </button>
          ))}
        </div>
      </section>

      <button className="text-sm text-ink-soft underline underline-offset-4 hover:text-accent" onClick={reset}>
        {t("Restore the default look")}
      </button>
    </div>
  );
}

/** Slim switcher shown above the front page for quick changes. */
export function QuickStyleBar() {
  const { appearance, update } = useAppearance();
  const t = useT();
  return (
    <div className="mb-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-3 text-xs" aria-label={t("Newspaper style")}>
      <div role="radiogroup" aria-label={t("Quick layout")} className="inline-flex flex-wrap items-center gap-1">
        <span className="label mr-2">{t("Layout")}</span>
        {LAYOUT_INFO.map((l) => (
          <button
            key={l.id}
            role="radio"
            aria-checked={appearance.layout === l.id}
            onClick={() => update({ layout: l.id })}
            className={`px-2.5 py-1 transition ${appearance.layout === l.id ? "bg-ink text-paper" : "text-ink-soft hover:text-ink"}`}
          >
            {t(l.name)}
          </button>
        ))}
      </div>
      <label className="inline-flex items-center gap-2">
        <span className="label">{t("Theme")}</span>
        <select
          aria-label={t("Theme")}
          className="border border-rule bg-surface px-2 py-1 text-ink"
          value={appearance.theme}
          onChange={(e) => update({ theme: e.target.value as Appearance["theme"] })}
        >
          {THEME_INFO.map((n) => (
            <option key={n.id} value={n.id}>
              {t(n.name)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

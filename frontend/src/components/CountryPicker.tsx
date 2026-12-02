import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { geoApi, userApi } from "../services/endpoints";
import { Notice } from "./common";

const GLOBAL = "";

/**
 * Where the reader wants their news to be about. Global (the default) is the usual top stories for them, from everywhere;
 * a country narrows the paper, the front page and search to stories about it. India also offers states and big cities.
 */
export function CountryPicker({ variant = "compact" }: { variant?: "compact" | "full" }) {
  const { user, setUser } = useAuth();
  const t = useT();
  const qc = useQueryClient();
  const countries = useQuery({ queryKey: ["countries"], queryFn: geoApi.countries, staleTime: Infinity });
  const change = useMutation({
    mutationFn: ({ country, region }: { country: string | null; region: string | null }) => userApi.setCountry(country, region),
    onSuccess: (u) => {
      setUser(u);
      qc.invalidateQueries(); // the paper, news and search are all about a different place now
    },
  });

  const country = user?.country ?? GLOBAL;
  const region = user?.region ?? "";
  const info = countries.data?.find((c) => c.code === country);
  const full = variant === "full";
  const selectClass = "border border-rule bg-paper px-2 py-1.5 text-sm text-ink focus:border-ink" + (full ? " min-w-[12rem]" : "");

  return (
    <div className={full ? "" : "inline-flex flex-wrap items-center justify-center gap-2"} data-testid="country-picker">
      <label className={`inline-flex items-center gap-1.5 ${full ? "label mr-3" : "text-xs text-ink-soft"}`}>
        <Globe2 className="h-4 w-4 shrink-0" aria-hidden />
        <span className={full ? "" : "sr-only"}>{t("Country")}</span>
        <select
          className={selectClass}
          value={country}
          disabled={change.isPending || countries.isLoading}
          onChange={(e) => change.mutate({ country: e.target.value || null, region: null })}
        >
          <option value={GLOBAL}>{t("Global")}</option>
          {countries.data?.map((c) => (
            <option key={c.code} value={c.code}>
              {t(c.name)}
            </option>
          ))}
        </select>
      </label>
      {info && info.regions.length > 0 && (
        <label className={`inline-flex items-center gap-1.5 ${full ? "label" : "text-xs text-ink-soft"}`}>
          <span className="sr-only">{t("State or city")}</span>
          <select
            className={selectClass}
            value={region}
            disabled={change.isPending}
            onChange={(e) => change.mutate({ country, region: e.target.value || null })}
          >
            <option value="">{t("Whole country")}</option>
            {info.regions.map((r) => (
              <option key={r.slug} value={r.slug}>
                {t(r.name)}
              </option>
            ))}
          </select>
        </label>
      )}
      {full && (
        <p className="mt-3 text-xs text-ink-mute">
          {t("Global shows the top stories for you from everywhere. Choosing a country shows news from that country's own news outlets, in your paper, on the front page and in search. If a country has few recent stories, your edition is shorter, not filled with news from elsewhere.")}
        </p>
      )}
      {change.isError && (
        <div className="mt-3">
          <Notice tone="error">{t(errorMessage(change.error))}</Notice>
        </div>
      )}
    </div>
  );
}

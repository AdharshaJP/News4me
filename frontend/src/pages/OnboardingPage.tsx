import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Notice } from "../components/common";
import { ReadingTimeSelector } from "../components/ReadingTimeSelector";
import { TopicPicker } from "../components/TopicPicker";
import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { prefApi } from "../services/endpoints";
import type { ReadingBudget } from "../types";

export function OnboardingPage() {
  const { user, refreshUser } = useAuth();
  const navigate = useNavigate();
  const t = useT();
  const { data } = useQuery({ queryKey: ["preferences"], queryFn: prefApi.get });
  const [selected, setSelected] = useState<string[]>([]);
  const [budget, setBudget] = useState<ReadingBudget>(10);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const toggle = (t: string) => setSelected((s) => (s.includes(t) ? s.filter((x) => x !== t) : [...s, t]));

  async function finish() {
    setError(null);
    setBusy(true);
    try {
      await prefApi.put({ topics: selected, reading_budget: budget, complete_onboarding: true });
      await refreshUser();
      navigate("/app", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl" style={{ maxWidth: "42rem" }}>
      <p className="label">{user ? t("Welcome, {name}", { name: user.name.split(" ")[0] }) : t("Welcome")}</p>
      <h1 className="mt-2 font-serif text-4xl font-bold leading-tight">{t("What do you want to read?")}</h1>
      <p className="mt-3 text-ink-soft">{t("Pick a few topics. Your newspaper will learn from what you read, and you can change this any time.")}</p>

      <div className="mt-8">
        <TopicPicker topics={data?.available_topics ?? FALLBACK_TOPICS} selected={selected} onToggle={toggle} />
      </div>

      <div className="mt-10 border-t border-rule pt-8">
        <h2 className="font-serif text-2xl font-bold">{t("How much time do you usually have?")}</h2>
        <p className="mb-5 mt-1 text-sm text-ink-soft">{t("This sets the length of your daily edition.")}</p>
        <ReadingTimeSelector value={budget} onChange={setBudget} />
      </div>

      {error && (
        <div className="mt-6">
          <Notice tone="error">{t(error)}</Notice>
        </div>
      )}
      <div className="mt-10 flex items-center justify-between gap-4">
        <p className="text-sm text-ink-mute">{selected.length === 0 ? t("Choose at least one topic") : t("{n} selected", { n: selected.length })}</p>
        <button className="btn" disabled={selected.length === 0 || busy} onClick={finish}>
          {busy ? t("Preparing…") : t("Print my first edition")}
        </button>
      </div>
    </div>
  );
}

const FALLBACK_TOPICS = ["Technology", "AI", "Business", "Finance", "Science", "Sports", "Entertainment", "World", "India", "Startups", "Gaming", "Health", "Environment", "Education"];

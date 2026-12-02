import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import type { Edition, Story, User } from "../types";

export function renderWithProviders(ui: ReactElement, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

export const user: User = {
  id: "u1", name: "Asha Demo", email: "asha@example.com", is_verified: true, onboarded: true,
  default_reading_budget: 10, appearance: { theme: "classic", layout: "broadsheet", text_size: "medium" }, language: "en", display_name: "Asha", is_admin: false, created_at: "2026-10-01T00:00:00Z",
};

let n = 0;
export function story(section: Story["section"], title: string, extra: Partial<Story> = {}): Story {
  n += 1;
  return {
    id: `s${n}`, section, position: n, story_type: "standard", summary: `Summary of ${title}.`, why_it_matters: null,
    why_recommended: "Because you follow AI.", reasons: ["You follow AI", "This is a recent development"],
    what_changed: null, related: [],
    article: {
      id: `a${n}`, title, description: null, source_name: "Harbor Wire", url: `https://example.com/${n}`, image_url: null,
      category: "technology", published_at: new Date(Date.now() - 3600_000).toISOString(), coverage_count: 1,
    },
    ...extra,
  };
}

export function makeEdition(budget = 10): Edition {
  n = 0; // deterministic ids: main story is always a1
  const sec = (section: Story["section"], title: string, stories: Story[]) => ({ section, title, stories });
  return {
    id: "e1", edition_date: "2026-10-01", reading_budget: budget, generated_at: "2026-10-01T05:00:00Z", version: 1,
    is_fallback: false, notice: null, story_count: 5,
    sections: [
      sec("MAIN_STORY", "The Main Story", [story("MAIN_STORY", "Lumen Labs opens Atlas-2 registration", { why_it_matters: "It sets a price for AI agents." })]),
      sec("YOUR_INTERESTS", "Your Interests", [story("YOUR_INTERESTS", "Open-source model matches rivals")]),
      sec("WHAT_CHANGED", "What Changed Today", [story("WHAT_CHANGED", "Orbital Dynamics delays lunar flyby", {
        what_changed: { previous_article_id: "x", previous_title: "Orbital Dynamics schedules flyby", yesterday: "Flyby set for March.", today: "Flyby moved to June.", new: "Heat shield tests showed wear.", still_unclear: "New test date.", ai_generated: true },
      })]),
      sec("QUICK_READS", "Quick Reads", [story("QUICK_READS", "Stocks edge higher")]),
      sec("BEYOND_YOUR_BUBBLE", "Beyond Your Bubble", [story("BEYOND_YOUR_BUBBLE", "Six nations sign trade corridor deal", {
        reasons: ["You don't usually read this topic, but we included it because it is significant today."],
      })]),
    ],
  };
}

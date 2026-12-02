import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppearanceProvider } from "../context/AppearanceContext";
import { ArchiveDayPage, ArchivePage } from "../pages/ArchivePages";
import { NewspaperPage } from "../pages/NewspaperPage";
import { addDays, versionLabel } from "../utils/format";
import type { ArchiveDay, ArchiveMonth } from "../types";
import { makeEdition, renderWithProviders, user } from "./utils";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user, setUser: vi.fn() }) }));
vi.mock("../services/endpoints", () => ({
  archiveApi: { month: vi.fn(), day: vi.fn() },
  editionApi: { today: vi.fn(), regenerate: vi.fn() },
  geoApi: { countries: vi.fn().mockResolvedValue([]) },
  prefApi: { setBudget: vi.fn().mockResolvedValue({}) },
  savedApi: { ids: vi.fn().mockResolvedValue([]), save: vi.fn(), unsave: vi.fn() },
  interactionApi: { record: vi.fn().mockResolvedValue({}) },
  threadApi: { articleIds: vi.fn().mockResolvedValue({}), follow: vi.fn(), unfollow: vi.fn() },
}));
vi.mock("../services/api", () => ({
  errorMessage: (e: { response?: { data?: { detail?: string } }; message?: string }) => e?.response?.data?.detail ?? e?.message ?? "Something went wrong.",
  api: { put: vi.fn().mockResolvedValue({ data: {} }) },
}));

import { archiveApi, editionApi } from "../services/endpoints";

const month = (m: string, days: ArchiveMonth["days"] = []): ArchiveMonth => ({ month: m, today: "2026-10-02", retention_days: 90, days });
const printed = "2026-09-30T08:00:00Z";
const reprint = "2026-09-30T14:15:00Z";

function archiveDay(over: Partial<ArchiveDay> = {}): ArchiveDay {
  const edition = makeEdition(10);
  edition.edition_date = "2026-09-30";
  edition.generated_at = printed;
  return {
    date: "2026-09-30", budget: 10, version: 1, kind: "printed", retention_days: 90, edition,
    available: [
      { budget: 10, label: "10-minute edition", versions: [{ version: 1, kind: "printed", generated_at: printed }, { version: 2, kind: "reprint", generated_at: reprint }] },
      { budget: 2, label: "2-minute edition", versions: [{ version: 1, kind: "printed", generated_at: printed }] },
    ],
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(editionApi.today).mockImplementation(async (b) => ({ ...makeEdition(b ?? 10), edition_date: "2026-10-02" }));
});

describe("date helpers", () => {
  it("shifts dates across month and year boundaries", () => {
    expect(addDays("2026-10-01", -1)).toBe("2026-09-30");
    expect(addDays("2026-01-01", -1)).toBe("2025-12-31");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });
  it("labels printings in local time", () => {
    expect(versionLabel("printed", printed)).toMatch(/^Printed \d{1,2}:\d{2}/);
    expect(versionLabel("reprint", reprint)).toMatch(/^Reprint \d{1,2}:\d{2}/);
  });
});

describe("archive calendar", () => {
  it("makes only days with a saved paper openable", async () => {
    vi.mocked(archiveApi.month).mockResolvedValue(month("2026-09", [{ date: "2026-09-30", budgets: [2, 10], story_count: 12, versions: 3 }]));
    renderWithProviders(<ArchivePage />, "/app/archive?month=2026-09");
    const grid = await screen.findByTestId("calendar");
    expect(screen.getByRole("heading", { name: "September 2026" })).toBeInTheDocument();
    const links = within(grid).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/app/archive/2026-09-30");
    expect(within(grid).getAllByRole("gridcell")).toHaveLength(30);
    expect(screen.getByText(/kept exactly as it was printed, for 90 days/i)).toBeInTheDocument();
  });

  it("offers yesterday's paper and navigates months without going into the future", async () => {
    vi.mocked(archiveApi.month).mockImplementation(async (m) => month(m ?? "2026-10"));
    renderWithProviders(<ArchivePage />, "/app/archive");
    expect(await screen.findByRole("link", { name: /yesterday's paper/i })).toHaveAttribute("href", "/app/archive/2026-10-01");
    expect(screen.getByRole("button", { name: /next month/i })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /previous month/i }));
    await waitFor(() => expect(archiveApi.month).toHaveBeenCalledWith("2026-09"));
    expect(await screen.findByRole("heading", { name: "September 2026" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next month/i })).toBeEnabled();
  });

  it("has a calm empty state and a retryable error", async () => {
    vi.mocked(archiveApi.month).mockRejectedValueOnce(new Error("boom")).mockResolvedValue(month("2026-10"));
    renderWithProviders(<ArchivePage />, "/app/archive");
    await userEvent.click(await screen.findByRole("button", { name: /try again/i }));
    expect(await screen.findByText(/No papers were saved this month/i)).toBeInTheDocument();
  });
});

describe("archived paper", () => {
  const renderDay = (url = "/app/archive/2026-09-30") =>
    renderWithProviders(
      <AppearanceProvider>
        <Routes>
          <Route path="/app/archive/:date" element={<ArchiveDayPage />} />
          <Route path="/app/archive" element={<p>calendar</p>} />
        </Routes>
      </AppearanceProvider>,
      url,
    );

  it("renders the frozen edition read-only with its date, length and printing", async () => {
    vi.mocked(archiveApi.day).mockResolvedValue(archiveDay());
    renderDay();
    const banner = await screen.findByTestId("archive-banner");
    expect(banner).toHaveTextContent("Archived edition · read-only");
    expect(banner).toHaveTextContent("Wednesday · September 30, 2026");
    expect(banner).toHaveTextContent("10-minute edition");
    expect(banner).toHaveTextContent(/Printed \d/);
    expect(await screen.findByTestId("main-story")).toHaveTextContent("Lumen Labs opens Atlas-2 registration");
    expect(screen.getByTestId("end-of-edition")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /read original/i }).length).toBeGreaterThan(0);
  });

  it("lets you switch length and printing, labelled by time", async () => {
    vi.mocked(archiveApi.day).mockResolvedValue(archiveDay());
    renderDay();
    await screen.findByTestId("archive-banner");
    const lengths = screen.getByRole("radiogroup", { name: /edition length/i });
    expect(within(lengths).getAllByRole("radio").map((r) => r.textContent)).toEqual(["10-minute edition", "2-minute edition"]); // reader's length first
    const printings = screen.getByRole("radiogroup", { name: /printing/i });
    const labels = within(printings).getAllByRole("radio").map((r) => r.textContent);
    expect(labels[0]).toMatch(/^Printed /);
    expect(labels[1]).toMatch(/^Reprint /);

    await userEvent.click(within(printings).getAllByRole("radio")[1]);
    await waitFor(() => expect(archiveApi.day).toHaveBeenLastCalledWith("2026-09-30", { budget: 10, version: 2 }));
    await userEvent.click(within(screen.getByRole("radiogroup", { name: /edition length/i })).getByRole("radio", { name: "2-minute edition" }));
    await waitFor(() => expect(archiveApi.day).toHaveBeenLastCalledWith("2026-09-30", { budget: 2, version: undefined }));
  });

  it("hides the pickers when there is only one length and one printing", async () => {
    vi.mocked(archiveApi.day).mockResolvedValue(archiveDay({ available: [{ budget: 10, label: "10-minute edition", versions: [{ version: 1, kind: "printed", generated_at: printed }] }] }));
    renderDay();
    await screen.findByTestId("archive-banner");
    expect(screen.queryByRole("radiogroup", { name: /edition length/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: /printing/i })).not.toBeInTheDocument();
  });

  it("explains a day with no saved paper, with a way back", async () => {
    vi.mocked(archiveApi.day).mockRejectedValue(Object.assign(new Error("nope"), { response: { status: 404 } }));
    renderDay("/app/archive/2020-01-01");
    expect(await screen.findByText(/No paper was saved for that day/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /back to past editions/i })).toHaveAttribute("href", "/app/archive");
  });
});

describe("front page links and reprint limit", () => {
  it("links to yesterday's paper and the archive", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    expect(await screen.findByRole("link", { name: /yesterday's paper/i })).toHaveAttribute("href", "/app/archive/2026-10-01");
    expect(screen.getByRole("link", { name: /past editions/i })).toHaveAttribute("href", "/app/archive");
  });

  it("shows the plain reprint-limit message and keeps the current edition", async () => {
    vi.mocked(editionApi.regenerate).mockRejectedValue({ response: { status: 429, data: { detail: "You've reached today's reprint limit (5). Your current edition is still here, and you can reprint again tomorrow." } } });
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    await userEvent.click(await screen.findByRole("button", { name: /reprint this edition/i }));
    expect(await screen.findByText(/reprint limit \(5\)/i)).toBeInTheDocument();
    expect(screen.getByTestId("main-story")).toBeInTheDocument();
  });
});

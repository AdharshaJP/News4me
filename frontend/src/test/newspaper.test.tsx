import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppearanceProvider } from "../context/AppearanceContext";
import { NewspaperPage } from "../pages/NewspaperPage";
import { makeEdition, renderWithProviders, user } from "./utils";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user, setUser: vi.fn() }) }));
vi.mock("../services/endpoints", () => ({
  editionApi: { today: vi.fn(), regenerate: vi.fn() },
  geoApi: { countries: vi.fn().mockResolvedValue([]) },
  prefApi: { setBudget: vi.fn().mockResolvedValue({}) },
  savedApi: { ids: vi.fn(), save: vi.fn().mockResolvedValue({}), unsave: vi.fn().mockResolvedValue({}) },
  interactionApi: { record: vi.fn().mockResolvedValue({}) },
  threadApi: { articleIds: vi.fn().mockResolvedValue({}), follow: vi.fn(), unfollow: vi.fn() },
}));
vi.mock("../services/api", () => ({ errorMessage: () => "We couldn't load your edition.", api: { put: vi.fn().mockResolvedValue({ data: {} }) } }));

import { editionApi, interactionApi, prefApi, savedApi } from "../services/endpoints";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(editionApi.today).mockImplementation(async (b) => makeEdition(b ?? 10));
  vi.mocked(savedApi.ids).mockResolvedValue([]);
  vi.mocked(interactionApi.record).mockResolvedValue({} as never);
});

describe("newspaper", () => {
  it("renders every section in order and ends finitely", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    expect(await screen.findByTestId("main-story")).toHaveTextContent("Lumen Labs opens Atlas-2 registration");
    expect(screen.getByText(/5 stories selected for you/)).toBeInTheDocument();

    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["The Main Story", "Your Interests", "What Changed Today", "Quick Reads", "Beyond Your Bubble"]);

    const changed = screen.getByTestId("what-changed");
    expect(within(changed).getByText("Yesterday")).toBeInTheDocument();
    expect(within(changed).getByText("Heat shield tests showed wear.")).toBeInTheDocument();
    expect(within(changed).getByText("Still unclear")).toBeInTheDocument();

    expect(screen.getByText(/You don't usually read these topics/)).toBeInTheDocument();
    expect(screen.getByTestId("end-of-edition")).toHaveTextContent(/reached the end/i);
    expect(screen.getByTestId("end-of-edition")).toHaveTextContent(/come back tomorrow/i);
  });

  it("always links to the original publisher", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    await screen.findByTestId("main-story");
    const links = screen.getAllByRole("link", { name: /read original/i });
    expect(links.length).toBeGreaterThanOrEqual(5);
    links.forEach((l) => {
      expect(l).toHaveAttribute("href", expect.stringMatching(/^https:\/\/example\.com\//));
      expect(l).toHaveAttribute("rel", expect.stringContaining("noopener"));
    });
  });

  it("explains a recommendation on demand without exposing scores", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const main = await screen.findByTestId("main-story");
    expect(within(main).queryByText("You follow AI")).not.toBeInTheDocument();
    await userEvent.click(within(main).getByRole("button", { name: /why this story/i }));
    expect(within(main).getByText("You follow AI")).toBeVisible();
    expect(within(main).getByText(/why you're seeing this/i)).toBeVisible();
    expect(main.textContent).not.toMatch(/score|0\.\d/i);
  });

  it("switching reading time reloads the edition and remembers the choice", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    await screen.findByTestId("main-story");
    await userEvent.click(screen.getByRole("radio", { name: "2 MIN" }));
    await waitFor(() => expect(editionApi.today).toHaveBeenCalledWith(2));
    expect(prefApi.setBudget).toHaveBeenCalledWith(2);
    expect(screen.getByRole("radio", { name: "2 MIN" })).toHaveAttribute("aria-checked", "true");
  });

  it("shows the fallback notice instead of a blank page", async () => {
    vi.mocked(editionApi.today).mockResolvedValue({
      ...makeEdition(), is_fallback: true, notice: "We couldn't generate your personalized edition right now. Here are today's latest stories instead.",
    });
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    expect(await screen.findByText(/couldn't generate your personalized edition/i)).toBeInTheDocument();
    expect(screen.getByTestId("main-story")).toBeInTheDocument();
  });

  it("shows a retryable error when the edition cannot load", async () => {
    vi.mocked(editionApi.today).mockRejectedValueOnce(new Error("boom"));
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    expect(await screen.findByText("We hit a snag")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByTestId("main-story")).toBeInTheDocument();
  });
});

describe("saving and reading signals", () => {
  it("saves and unsaves a story optimistically", async () => {
    vi.mocked(savedApi.ids).mockResolvedValueOnce([]).mockResolvedValue(["a1"]);
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const main = await screen.findByTestId("main-story");
    await userEvent.click(within(main).getByRole("button", { name: /save story/i }));
    await waitFor(() => expect(savedApi.save).toHaveBeenCalledWith("a1"));
    expect(await within(main).findByRole("button", { name: /remove from saved/i })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(main).getByRole("button", { name: /remove from saved/i }));
    await waitFor(() => expect(savedApi.unsave).toHaveBeenCalledWith("a1"));
  });

  it("reports OPEN when a headline is opened and LIKE/DISLIKE/SKIP reactions", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const main = await screen.findByTestId("main-story");
    await userEvent.click(within(main).getByRole("link", { name: "Lumen Labs opens Atlas-2 registration" }));
    expect(interactionApi.record).toHaveBeenCalledWith("a1", "OPEN", undefined);

    await userEvent.click(within(main).getByRole("button", { name: /more like this/i }));
    expect(interactionApi.record).toHaveBeenCalledWith("a1", "LIKE", undefined);
    expect(within(main).getByRole("button", { name: /more like this/i })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(main).getByRole("button", { name: /less like this/i }));
    expect(interactionApi.record).toHaveBeenCalledWith("a1", "DISLIKE", undefined);
  });

  it("skipping a story removes it from the page and tells the server", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const quick = await screen.findByTestId("quick-read");
    await userEvent.click(within(quick).getByRole("button", { name: /skip this story/i }));
    expect(interactionApi.record).toHaveBeenCalledWith(expect.any(String), "SKIP", undefined);
    await waitFor(() => expect(screen.queryByTestId("quick-read")).not.toBeInTheDocument());
  });
});

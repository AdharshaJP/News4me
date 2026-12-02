import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppearancePicker } from "../components/AppearancePicker";
import { AppearanceProvider, sanitize } from "../context/AppearanceContext";
import { NewspaperPage } from "../pages/NewspaperPage";
import { makeEdition, renderWithProviders, user } from "./utils";

const setUser = vi.fn();
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user, setUser }) }));
vi.mock("../services/endpoints", () => ({
  editionApi: { today: vi.fn(), regenerate: vi.fn() },
  geoApi: { countries: vi.fn().mockResolvedValue([]) },
  prefApi: { setBudget: vi.fn().mockResolvedValue({}) },
  savedApi: { ids: vi.fn().mockResolvedValue([]), save: vi.fn(), unsave: vi.fn() },
  interactionApi: { record: vi.fn().mockResolvedValue({}) },
  threadApi: { articleIds: vi.fn().mockResolvedValue({}), follow: vi.fn(), unfollow: vi.fn() },
}));
vi.mock("../services/api", () => ({ errorMessage: () => "x", api: { put: vi.fn() } }));

import { api } from "../services/api";
import { editionApi } from "../services/endpoints";

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.mocked(api.put).mockResolvedValue({ data: user } as never);
  vi.mocked(editionApi.today).mockImplementation(async (b) => makeEdition(b ?? 10));
});

describe("sanitize", () => {
  it("falls back to defaults for unknown or tampered values", () => {
    expect(sanitize({ theme: "neon", layout: "infinite", text_size: 9 })).toEqual({ theme: "classic", layout: "broadsheet", text_size: "medium" });
    expect(sanitize(null)).toEqual({ theme: "classic", layout: "broadsheet", text_size: "medium" });
    expect(sanitize({ theme: "sepia", layout: "reader", text_size: "large" })).toEqual({ theme: "sepia", layout: "reader", text_size: "large" });
  });
});

describe("appearance picker", () => {
  it("applies a theme and text size instantly, saves to the account, and remembers locally", async () => {
    renderWithProviders(<AppearanceProvider><AppearancePicker /></AppearanceProvider>);
    await userEvent.click(screen.getByRole("radio", { name: /night press/i }));
    expect(document.documentElement.dataset.theme).toBe("evening");
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/api/users/me/appearance", { theme: "evening", layout: "broadsheet", text_size: "medium" }));
    expect(JSON.parse(localStorage.getItem("n4m-appearance")!).theme).toBe("evening");

    await userEvent.click(screen.getByRole("radio", { name: "large text" }));
    expect(document.documentElement.dataset.textSize).toBe("large");
    expect(screen.getByRole("radio", { name: /night press/i })).toHaveAttribute("aria-checked", "true");
  });

  it("restores the default look", async () => {
    renderWithProviders(<AppearanceProvider><AppearancePicker /></AppearanceProvider>);
    await userEvent.click(screen.getByRole("radio", { name: /sepia press/i }));
    await userEvent.click(screen.getByRole("button", { name: /restore the default look/i }));
    expect(document.documentElement.dataset.theme).toBe("classic");
  });

  it("keeps the choice applied even if saving to the server fails", async () => {
    vi.mocked(api.put).mockRejectedValue(new Error("offline"));
    renderWithProviders(<AppearanceProvider><AppearancePicker /></AppearanceProvider>);
    await userEvent.click(screen.getByRole("radio", { name: /high contrast/i }));
    expect(document.documentElement.dataset.theme).toBe("contrast");
  });
});

describe("front page layouts", () => {
  it("switching layout re-lays out the same edition without refetching it", async () => {
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const main = await screen.findByTestId("main-story");
    const root = main.closest("[data-layout]") as HTMLElement;
    expect(root.dataset.layout).toBe("broadsheet");
    const calls = vi.mocked(editionApi.today).mock.calls.length;

    for (const [name, id] of [["Magazine", "magazine"], ["Compact", "compact"], ["Reader", "reader"]] as const) {
      await userEvent.click(screen.getByRole("radio", { name }));
      expect(root.dataset.layout).toBe(id);
      expect(screen.getByTestId("main-story")).toBeInTheDocument(); // same stories, every layout
      expect(screen.getByTestId("end-of-edition")).toBeInTheDocument();
    }
    expect(root).toHaveClass("max-w-reading");
    expect(vi.mocked(editionApi.today).mock.calls.length).toBe(calls);
  });
});

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CountryPicker } from "../components/CountryPicker";
import { LanguageProvider, translate } from "../i18n";
import { hi } from "../i18n/hi";
import { ta } from "../i18n/ta";
import { renderWithProviders } from "./utils";

const auth = vi.hoisted(() => ({ user: { language: "en", country: null, region: null } as Record<string, unknown>, setUser: vi.fn() }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: auth.user, setUser: auth.setUser }) }));
vi.mock("../services/api", () => ({ errorMessage: () => "Something went wrong." }));
vi.mock("../services/endpoints", () => ({
  geoApi: {
    countries: vi.fn().mockResolvedValue([
      { code: "IN", name: "India", regions: [{ slug: "tamil-nadu", name: "Tamil Nadu" }, { slug: "kerala", name: "Kerala" }] },
      { code: "US", name: "United States", regions: [] },
    ]),
  },
  userApi: { setCountry: vi.fn() },
}));

import { userApi } from "../services/endpoints";

const setCountry = vi.mocked(userApi.setCountry);

beforeEach(() => {
  vi.clearAllMocks();
  auth.user = { language: "en", country: null, region: null };
  setCountry.mockImplementation(async (country, region) => ({ ...auth.user, country, region }) as never);
});

const view = () => renderWithProviders(<LanguageProvider><CountryPicker /></LanguageProvider>);

describe("country picker", () => {
  it("starts on Global and offers the countries", async () => {
    view();
    const select = await screen.findByRole("combobox", { name: /country/i });
    expect(select).toHaveValue("");
    await screen.findByRole("option", { name: "India" });
    expect(screen.getByRole("option", { name: "United States" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Global" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /state or city/i })).not.toBeInTheDocument(); // regions only once a country has them
  });

  it("saves the choice and signs the new country into the session", async () => {
    view();
    await screen.findByRole("option", { name: "India" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /country/i }), "IN");
    await waitFor(() => expect(setCountry).toHaveBeenCalledWith("IN", null));
    await waitFor(() => expect(auth.setUser).toHaveBeenCalledWith(expect.objectContaining({ country: "IN" })));
  });

  it("offers India's states and cities, and going back to Global clears the region", async () => {
    auth.user = { language: "en", country: "IN", region: "kerala" };
    view();
    const region = await screen.findByRole("combobox", { name: /state or city/i });
    await screen.findByRole("option", { name: "Tamil Nadu" });
    expect(region).toHaveValue("kerala");
    await userEvent.selectOptions(region, "tamil-nadu");
    await waitFor(() => expect(setCountry).toHaveBeenCalledWith("IN", "tamil-nadu"));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /country/i }), "");
    await waitFor(() => expect(setCountry).toHaveBeenLastCalledWith(null, null));
  });

  it("shows a calm error if the choice can't be saved", async () => {
    setCountry.mockRejectedValue(new Error("boom"));
    view();
    await screen.findByRole("option", { name: "India" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /country/i }), "IN");
    expect(await screen.findByText("Something went wrong.")).toBeInTheDocument();
  });

  it("is written in the reader's language", async () => {
    auth.user = { language: "ta", country: null, region: null };
    view();
    expect(await screen.findByRole("option", { name: "இந்தியா" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: ta["Global"] })).toBeInTheDocument();
  });
});

describe("the server's country notices are translated around the place name", () => {
  it("keeps the number and translates the place", () => {
    const shorter = translate("hi", "Only 3 recent stories are from India so far, so this edition is shorter.");
    expect(shorter).toBe("भारत के स्रोतों से अब तक सिर्फ़ 3 हाल की खबरें हैं, इसलिए यह संस्करण छोटा है।");
    expect(translate("ta", "Only 1 recent story is from Kerala so far, so this edition is shorter.")).toContain(ta["Kerala"]);
    expect(translate("hi", "There are no recent stories from Japan yet. Check back soon, or switch to Global.")).toContain(hi["Japan"]);
  });
});

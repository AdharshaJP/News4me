import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LanguageSwitch } from "../components/LanguageSwitch";
import { Masthead } from "../components/Masthead";
import { StoryHandlers } from "../components/StoryParts";
import { MainStory } from "../components/StoryViews";
import { LanguageProvider, translate } from "../i18n";
import { hi } from "../i18n/hi";
import { ta } from "../i18n/ta";
import { renderWithProviders, story } from "./utils";

const auth = vi.hoisted(() => ({ user: null as null | { language: string } }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: auth.user }) }));
vi.mock("../components/FollowButton", () => ({ FollowButton: () => null }));

const handlers: StoryHandlers = { isSaved: () => false, onSave: () => undefined, reactions: {}, onReact: () => undefined };
const inRange = (text: string, from: number, to: number) => [...text].some((c) => c.codePointAt(0)! >= from && c.codePointAt(0)! <= to);

beforeEach(() => {
  auth.user = null;
  localStorage.clear();
  document.documentElement.lang = "en";
});

describe("translate()", () => {
  it("returns the English text for English and for anything not in the table", () => {
    expect(translate("en", "Sign in")).toBe("Sign in");
    expect(translate("ta", "A sentence nobody has translated")).toBe("A sentence nobody has translated");
  });

  it("looks the text up and fills placeholders", () => {
    expect(translate("hi", "Sign in")).toBe(hi["Sign in"]);
    expect(translate("ta", "{n} stories selected for you", { n: 12 })).toBe("உங்களுக்காக 12 செய்திகள் தேர்ந்தெடுக்கப்பட்டன");
    expect(translate("en", "{n} stories selected for you", { n: 12 })).toBe("12 stories selected for you");
  });

  it("translates the server's sentences that wrap a topic or title", () => {
    expect(translate("hi", "You follow Technology")).toBe("आप प्रौद्योगिकी को फ़ॉलो करते हैं");
    expect(translate("ta", "It is being reported by 4 outlets")).toBe("இதை 4 ஊடகங்கள் வெளியிடுகின்றன");
    expect(translate("hi", "It follows up on a story you read: “Chip plant opens”")).toBe("यह आपकी पढ़ी खबर का अगला अपडेट है: “Chip plant opens”");
  });

  it("translates the one-line 'Because ...' explanation piece by piece", () => {
    const out = translate("hi", "Because you follow AI; this is a recent development.");
    expect(out).toContain("आप एआई को फ़ॉलो करते हैं");
    expect(out).toContain("यह एक ताज़ा घटनाक्रम है");
  });
});

describe("dictionaries", () => {
  const keys = Object.keys(ta);
  it("have the same entries in Tamil and Hindi", () => {
    expect(Object.keys(hi).sort()).toEqual(keys.slice().sort());
  });

  it("keep every {placeholder} exactly, so no number or name can go missing", () => {
    for (const key of keys) {
      const want = (key.match(/\{\w+\}/g) ?? []).sort();
      expect((ta[key].match(/\{\w+\}/g) ?? []).sort(), `ta: ${key}`).toEqual(want);
      expect((hi[key].match(/\{\w+\}/g) ?? []).sort(), `hi: ${key}`).toEqual(want);
    }
  });

  it("are written in the right script", () => {
    for (const key of keys) {
      expect(inRange(ta[key], 0x0b80, 0x0bff), `ta: ${key}`).toBe(true);
      expect(inRange(hi[key], 0x0900, 0x097f), `hi: ${key}`).toBe(true);
    }
  });
});

describe("the interface in the reader's language", () => {
  it("prints the masthead in Hindi for a Hindi reader", () => {
    auth.user = { language: "hi" };
    renderWithProviders(
      <LanguageProvider>
        <Masthead date="2026-10-01" forName="Vikram" stamp="10-minute edition" />
      </LanguageProvider>,
    );
    expect(screen.getByTestId("edition-number")).toHaveTextContent("खंड I · अंक 274");
    expect(screen.getByText("Vikram के लिए छपा")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("hi");
  });

  it("shows a translated headline in its language, keeps the original on hover, and translates the buttons", () => {
    auth.user = { language: "ta" };
    const s = story("MAIN_STORY", "Chip plant opens", { why_it_matters: null });
    s.article.title = "சிப் ஆலை திறக்கப்பட்டது";
    s.article.title_language = "ta";
    s.article.original_title = "Chip plant opens";
    renderWithProviders(
      <LanguageProvider>
        <MainStory story={s} h={handlers} />
      </LanguageProvider>,
    );
    const link = screen.getByRole("link", { name: "சிப் ஆலை திறக்கப்பட்டது" });
    expect(link.closest("h3")).toHaveAttribute("lang", "ta");
    expect(link.closest("h3")).toHaveAttribute("title", "Chip plant opens");
    expect(screen.getByRole("link", { name: ta["Read the story"] })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: ta["Save story"] })).toBeInTheDocument();
  });

  it("leaves English readers' interface exactly as before", () => {
    auth.user = { language: "en" };
    const s = story("MAIN_STORY", "Chip plant opens");
    renderWithProviders(
      <LanguageProvider>
        <MainStory story={s} h={handlers} />
      </LanguageProvider>,
    );
    expect(screen.getByRole("link", { name: "Read the story" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Chip plant opens" }).closest("h3")).not.toHaveAttribute("title");
  });
});

describe("language switch for signed-out visitors", () => {
  it("changes the page language, remembers it, and is hidden once signed in", async () => {
    const view = renderWithProviders(
      <LanguageProvider>
        <LanguageSwitch />
        <Masthead date="2026-10-01" />
      </LanguageProvider>,
    );
    await userEvent.selectOptions(screen.getByRole("combobox"), "ta");
    expect(screen.getByText(ta["Printed daily"])).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("ta");
    expect(localStorage.getItem("n4m-language")).toBe("ta");
    view.unmount();

    auth.user = { language: "hi" };
    renderWithProviders(
      <LanguageProvider>
        <LanguageSwitch />
      </LanguageProvider>,
    );
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});

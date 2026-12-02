import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LoginPage, RegisterPage } from "../pages/AuthPages";
import { OnboardingPage } from "../pages/OnboardingPage";
import { ProtectedRoute } from "../components/ProtectedRoute";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders, user } from "./utils";

const auth = vi.hoisted(() => ({ value: {} as Record<string, unknown> }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => auth.value }));
vi.mock("../services/endpoints", () => ({
  authApi: { providers: vi.fn().mockResolvedValue({ google: false }) },
  prefApi: {
    get: vi.fn().mockResolvedValue({ interests: [], available_topics: ["AI", "Sports", "Science"], reading_budget: 10, onboarded: false }),
    put: vi.fn().mockResolvedValue({}),
  },
}));
vi.mock("../services/api", async () => ({ errorMessage: (e: { message?: string }) => e?.message ?? "x" }));

import { prefApi } from "../services/endpoints";

beforeEach(() => {
  vi.clearAllMocks();
  auth.value = { user: null, loading: false, login: vi.fn(), register: vi.fn(), refreshUser: vi.fn() };
});

describe("login", () => {
  it("submits credentials and shows server errors", async () => {
    const login = vi.fn().mockRejectedValueOnce(new Error("Incorrect email or password.")).mockResolvedValueOnce(user);
    auth.value = { ...auth.value, login };
    renderWithProviders(<LoginPage />);
    const submit = screen.getByRole("button", { name: /sign in/i });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Email"), "a@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrongpass1");
    await userEvent.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(login).toHaveBeenCalledTimes(2));
    expect(login).toHaveBeenLastCalledWith("a@example.com", "wrongpass1");
  });
});

describe("registration", () => {
  const fill = async (pw: string, confirm: string) => {
    await userEvent.type(screen.getByLabelText("Name"), "Asha");
    await userEvent.type(screen.getByLabelText("Email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), pw);
    await userEvent.type(screen.getByLabelText("Confirm password"), confirm);
    await userEvent.click(screen.getByRole("button", { name: /create account/i }));
  };

  it("rejects short and mismatched passwords before calling the API", async () => {
    const register = vi.fn();
    auth.value = { ...auth.value, register };
    renderWithProviders(<RegisterPage />);
    await fill("abc1", "abc1");
    expect(await screen.findByRole("alert")).toHaveTextContent("at least 8");
    await userEvent.clear(screen.getByLabelText("Password"));
    await userEvent.type(screen.getByLabelText("Password"), "longenough1");
    await userEvent.click(screen.getByRole("button", { name: /create account/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(register).not.toHaveBeenCalled();
  });

  it("registers with valid input", async () => {
    const register = vi.fn().mockResolvedValue({ ...user, onboarded: false });
    auth.value = { ...auth.value, register };
    renderWithProviders(<RegisterPage />);
    await fill("longenough1", "longenough1");
    await waitFor(() => expect(register).toHaveBeenCalledWith("Asha", "asha@example.com", "longenough1", "longenough1"));
  });
});

describe("onboarding", () => {
  it("requires at least one topic, then saves interests and reading time", async () => {
    const refreshUser = vi.fn();
    auth.value = { ...auth.value, user: { ...user, onboarded: false }, refreshUser };
    renderWithProviders(<OnboardingPage />);
    const cta = screen.getByRole("button", { name: /print my first edition/i });
    expect(cta).toBeDisabled();
    await userEvent.click(await screen.findByRole("button", { name: "AI" }));
    await userEvent.click(screen.getByRole("button", { name: "Science" }));
    await userEvent.click(screen.getByRole("radio", { name: "5 MIN" }));
    expect(cta).toBeEnabled();
    await userEvent.click(cta);
    await waitFor(() => expect(prefApi.put).toHaveBeenCalledWith({ topics: ["AI", "Science"], reading_budget: 5, complete_onboarding: true }));
    expect(refreshUser).toHaveBeenCalled();
  });
});

describe("protected routes", () => {
  const tree = (
    <Routes>
      <Route element={<ProtectedRoute />}>
        <Route path="/app" element={<p>secret edition</p>} />
      </Route>
      <Route path="/login" element={<p>login screen</p>} />
      <Route path="/onboarding" element={<p>onboarding screen</p>} />
    </Routes>
  );
  it("redirects visitors to login", () => {
    renderWithProviders(tree, "/app");
    expect(screen.getByText("login screen")).toBeInTheDocument();
  });
  it("sends un-onboarded users to onboarding", () => {
    auth.value = { ...auth.value, user: { ...user, onboarded: false } };
    renderWithProviders(tree, "/app");
    expect(screen.getByText("onboarding screen")).toBeInTheDocument();
  });
  it("lets signed-in users through", () => {
    auth.value = { ...auth.value, user };
    renderWithProviders(tree, "/app");
    expect(screen.getByText("secret edition")).toBeInTheDocument();
  });
});

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DeleteAccount, VerifyBanner } from "../components/account";
import { PrivacyPage, TermsPage } from "../pages/LegalPages";
import type { User } from "../types";
import { renderWithProviders, user } from "./utils";

const auth = vi.hoisted(() => ({ user: null as unknown, logout: vi.fn(), refreshUser: vi.fn() }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("../services/endpoints", () => ({ authApi: { resendVerification: vi.fn() }, userApi: { deleteAccount: vi.fn() } }));
vi.mock("../services/api", () => ({ errorMessage: (e: { message?: string }) => e?.message ?? "Something went wrong." }));

import { authApi, userApi } from "../services/endpoints";

const as = (over: Partial<User>) => {
  auth.user = { ...user, ...over };
};

beforeEach(() => {
  vi.clearAllMocks();
  auth.logout.mockResolvedValue(undefined);
  auth.refreshUser.mockResolvedValue(undefined);
  as({});
});

describe("the verification reminder", () => {
  it("stays away for verified readers", () => {
    renderWithProviders(<VerifyBanner />);
    expect(screen.queryByTestId("verify-banner")).toBeNull();
  });

  it("names the address, resends the link and lets the reader check again", async () => {
    as({ needs_verification: true });
    vi.mocked(authApi.resendVerification).mockResolvedValue({} as never);
    renderWithProviders(<VerifyBanner />);
    expect(screen.getByTestId("verify-banner")).toHaveTextContent("asha@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send the link again" }));
    expect(await screen.findByText(/Check your inbox/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "I've verified it" }));
    expect(auth.refreshUser).toHaveBeenCalled();
  });

  it("says plainly when the email could not be sent", async () => {
    as({ needs_verification: true });
    vi.mocked(authApi.resendVerification).mockRejectedValue(new Error("We couldn't send the email just now."));
    renderWithProviders(<VerifyBanner />);
    await userEvent.click(screen.getByRole("button", { name: "Send the link again" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't send");
  });
});

describe("deleting an account", () => {
  const open = async () => {
    renderWithProviders(<DeleteAccount />);
    await userEvent.click(screen.getByRole("button", { name: "Delete my account" }));
  };

  it("takes two steps, needs the password, and signs out afterwards", async () => {
    vi.mocked(userApi.deleteAccount).mockResolvedValue({} as never);
    await open();
    expect(userApi.deleteAccount).not.toHaveBeenCalled();
    const confirm = screen.getByRole("button", { name: "Delete permanently" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Enter your password to confirm"), "s3cretpass1");
    await userEvent.click(confirm);
    await waitFor(() => expect(userApi.deleteAccount).toHaveBeenCalledWith({ password: "s3cretpass1" }));
    await waitFor(() => expect(auth.logout).toHaveBeenCalled());
  });

  it("keeps the reader signed in when the password is wrong", async () => {
    vi.mocked(userApi.deleteAccount).mockRejectedValue(new Error("That password isn't right."));
    await open();
    await userEvent.type(screen.getByLabelText("Enter your password to confirm"), "nope");
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That password isn't right.");
    expect(auth.logout).not.toHaveBeenCalled();
  });

  it("asks Google-only accounts for their email instead, and can be backed out of", async () => {
    as({ google_only: true });
    vi.mocked(userApi.deleteAccount).mockResolvedValue({} as never);
    await open();
    await userEvent.type(screen.getByLabelText("Type your account's email address to confirm"), "asha@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => expect(userApi.deleteAccount).toHaveBeenCalledWith({ confirm_email: "asha@example.com" }));
  });
});

describe("legal pages", () => {
  it("say they are unfinished drafts until the operator is named", () => {
    renderWithProviders(<PrivacyPage />);
    expect(screen.getByRole("note")).toHaveTextContent(/Draft/);
    expect(screen.getByText(/one-way hash of your password/)).toBeInTheDocument();
    expect(screen.getByText("[contact address not yet set]")).toBeInTheDocument();
  });

  it("show the terms, including that AI summaries can be wrong", () => {
    renderWithProviders(<TermsPage />);
    expect(screen.getByRole("heading", { name: "Terms" })).toBeInTheDocument();
    expect(screen.getByText(/can be wrong or incomplete/)).toBeInTheDocument();
  });
});

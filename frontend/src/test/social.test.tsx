import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FollowControls } from "../components/ReaderFollow";
import { FollowingPage, NotificationBell, NotificationsPage, ProfileEditor, ReaderProfilePage } from "../pages/SocialPages";
import type { AppNotification, ReaderCard, ReaderProfile } from "../types";
import { renderWithProviders, user } from "./utils";

const auth = vi.hoisted(() => ({ name: "Asha" as string | null, setUser: vi.fn() }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { ...user, display_name: auth.name, bio: null, avatar_color: null }, setUser: auth.setUser }) }));
vi.mock("../services/endpoints", () => ({
  socialApi: {
    profile: vi.fn(), search: vi.fn(), follow: vi.fn(), unfollow: vi.fn(), setNotify: vi.fn(), following: vi.fn(), followers: vi.fn(), setProfile: vi.fn(),
    notifications: vi.fn(), unread: vi.fn(), markRead: vi.fn(), markAllRead: vi.fn(), preferences: vi.fn(), setPreference: vi.fn(),
  },
}));
vi.mock("../services/api", () => ({
  errorMessage: (e: { response?: { data?: { detail?: string } }; message?: string }, fallback?: string) => e?.response?.data?.detail ?? e?.message ?? fallback ?? "Something went wrong.",
}));

import { socialApi } from "../services/endpoints";

const api = vi.mocked(socialApi);
const avatar = { initial: "A", color: "plum" };
const card = (name: string, over: Partial<ReaderCard> = {}): ReaderCard => ({ name, avatar: { initial: name[0], color: "ink" }, bio: null, is_you: false, i_follow: false, notify: null, follows_me: false, ...over });
const profile = (over: Partial<ReaderProfile> = {}): ReaderProfile => ({
  name: "Alex", avatar, bio: "Reads too much.", joined: "2026-08-15T00:00:00Z", followers: 12, following: 3, posts: 4, is_you: false, i_follow: false, notify: null, follows_me: false,
  mutual: { count: 0, names: [] }, recent: [], ...over,
});
const note = (id: string, over: Partial<AppNotification> = {}): AppNotification => ({
  id, kind: "follow_post", actor: card("Alex"), story_title: "OpenAI's latest announcement", post_id: `p-${id}`, post_title: "Is this the right call?", comment_id: null,
  created_at: new Date(Date.now() - 600_000).toISOString(), read: false, link: `/app/discussion/p-${id}`, ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
  auth.name = "Asha";
});

describe("follow controls", () => {
  it("follows, reveals this person's bell, and the bell is switched independently of the follow", async () => {
    api.follow.mockResolvedValue({ name: "Alex", i_follow: true, notify: true, followers: 13 });
    api.setNotify.mockResolvedValue({ name: "Alex", i_follow: true, notify: false, followers: 13 });
    renderWithProviders(<FollowControls name="Alex" iFollow={false} notify={null} />);
    expect(screen.queryByRole("button", { name: /turn (on|off) notifications/i })).not.toBeInTheDocument(); // no bell until you follow
    await userEvent.click(screen.getByRole("button", { name: "Follow Alex" }));
    await waitFor(() => expect(api.follow).toHaveBeenCalledWith("Alex"));
    const bell = await screen.findByRole("button", { name: "Turn off notifications for Alex" });
    expect(bell).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(bell);
    await waitFor(() => expect(api.setNotify).toHaveBeenCalledWith("Alex", false));
    expect(await screen.findByRole("button", { name: "Turn on notifications for Alex" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Unfollow Alex" })).toHaveAttribute("aria-pressed", "true"); // still following
    expect(api.unfollow).not.toHaveBeenCalled();
  });

  it("unfollowing removes the bell", async () => {
    api.unfollow.mockResolvedValue({ name: "Bea", i_follow: false, notify: null, followers: 0 });
    renderWithProviders(<FollowControls name="Bea" iFollow notify />);
    await userEvent.click(screen.getByRole("button", { name: "Unfollow Bea" }));
    await waitFor(() => expect(api.unfollow).toHaveBeenCalledWith("Bea"));
    await waitFor(() => expect(screen.queryByRole("button", { name: /notifications for Bea/i })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Follow Bea" })).toBeInTheDocument();
  });

  it("two controls for the same reader always agree", async () => {
    api.follow.mockResolvedValue({ name: "Alex", i_follow: true, notify: true, followers: 1 });
    renderWithProviders(
      <>
        <div data-testid="one"><FollowControls name="Alex" iFollow={false} notify={null} compact /></div>
        <div data-testid="two"><FollowControls name="Alex" iFollow={false} notify={null} compact /></div>
      </>,
    );
    await userEvent.click(within(screen.getByTestId("one")).getByRole("button", { name: "Follow Alex" }));
    expect(await within(screen.getByTestId("two")).findByRole("button", { name: "Unfollow Alex" })).toBeInTheDocument();
  });

  it("is not offered for yourself, and needs a public display name", async () => {
    const { unmount } = renderWithProviders(<FollowControls name="Asha" iFollow={false} notify={null} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    unmount();
    auth.name = null;
    renderWithProviders(<FollowControls name="Alex" iFollow={false} notify={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Follow Alex" }));
    expect(api.follow).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Follow Alex" })).toHaveAttribute("title", "Choose a display name in Settings to follow readers.");
  });

  it("shows the server's reason when following is refused", async () => {
    api.follow.mockRejectedValue(Object.assign(new Error("x"), { response: { data: { detail: "You can follow up to 2000 readers." } } }));
    renderWithProviders(<FollowControls name="Alex" iFollow={false} notify={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Follow Alex" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You can follow up to 2000 readers.");
  });
});

function profileAt(name: string) {
  return renderWithProviders(<Routes><Route path="/app/readers/:name" element={<ReaderProfilePage />} /></Routes>, `/app/readers/${encodeURIComponent(name)}`);
}

describe("public profile", () => {
  it("shows the public facts and nothing private", async () => {
    api.profile.mockResolvedValue(profile({
      follows_me: true, mutual: { count: 5, names: ["Ann", "Bob", "Cat"] },
      recent: [
        { kind: "post", post_id: "p1", comment_id: null, text: "Atlas-2 pricing", story_title: "Lumen Labs opens registration", created_at: new Date().toISOString(), score: 7, replies: 3 },
        { kind: "comment", post_id: "p2", comment_id: "c2", text: "A top-level thought", story_title: "Chip plant opens", created_at: new Date().toISOString(), score: 1, replies: 0 },
      ],
    }));
    const { container } = profileAt("Alex");
    expect(await screen.findByRole("heading", { name: "Alex" })).toBeInTheDocument();
    expect(screen.getByText("Reads too much.")).toBeInTheDocument();
    expect(screen.getByText("Joined August 2026")).toBeInTheDocument();
    expect(screen.getByText("Followers", { selector: "dt" }).nextElementSibling).toHaveTextContent("12");
    expect(screen.getByText("Discussion posts", { selector: "dt" }).nextElementSibling).toHaveTextContent("4");
    expect(screen.getByText("Follows you")).toBeInTheDocument();
    expect(screen.getByTestId("mutual")).toHaveTextContent("5 of the people you follow also follow Alex: Ann, Bob, Cat and 2 more");
    expect(screen.getByRole("link", { name: "Atlas-2 pricing" })).toHaveAttribute("href", "/app/discussion/p1");
    expect(screen.getByRole("link", { name: "A top-level thought" })).toHaveAttribute("href", "/app/discussion/p2?comment=c2");
    expect(screen.getByRole("button", { name: "Follow Alex" })).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/@|password|email/i);
  });

  it("on your own profile offers Edit instead of Follow", async () => {
    api.profile.mockResolvedValue(profile({ name: "Asha", is_you: true }));
    profileAt("Asha");
    expect(await screen.findByRole("link", { name: "Edit your profile" })).toHaveAttribute("href", "/app/preferences#profile");
    expect(screen.queryByRole("button", { name: /follow/i })).not.toBeInTheDocument();
  });

  it("explains an unknown reader kindly instead of a blank page", async () => {
    api.profile.mockRejectedValue(Object.assign(new Error("x"), { response: { data: { detail: "We couldn't find a reader with that name." } } }));
    profileAt("Nobody");
    expect(await screen.findByText("We couldn't find a reader with that name.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Find readers" })).toBeInTheDocument();
  });

  it("looks the reader up by the name in the address, including spaces", async () => {
    api.profile.mockResolvedValue(profile({ name: "Maya Rao" }));
    profileAt("Maya Rao");
    await screen.findByRole("heading", { name: "Maya Rao" });
    expect(api.profile).toHaveBeenCalledWith("Maya Rao");
  });
});

describe("people page", () => {
  it("lists who you follow with a bell each, pages on request, and filters by name", async () => {
    api.following.mockImplementation(async (cursor, q) => {
      if (q === "bea") return { items: [card("Bea", { i_follow: true, notify: false })], next_cursor: null };
      return cursor
        ? { items: [card("Cat", { i_follow: true, notify: true })], next_cursor: null }
        : { items: [card("Ann", { i_follow: true, notify: true }), card("Bob", { i_follow: true, notify: false })], next_cursor: "next" };
    });
    renderWithProviders(<FollowingPage />);
    expect(await screen.findByText("Ann")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn off notifications for Ann" })).toBeInTheDocument(); // independent bells
    expect(screen.getByRole("button", { name: "Turn on notifications for Bob" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Cat")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Filter by name"), "bea");
    expect(await screen.findByText("Bea")).toBeInTheDocument();
    expect(screen.queryByText("Ann")).not.toBeInTheDocument();
  });

  it("shows followers with 'Follows you', and a friendly empty state", async () => {
    api.following.mockResolvedValue({ items: [], next_cursor: null });
    api.followers.mockResolvedValue({ items: [card("Dee", { follows_me: true })], next_cursor: null });
    renderWithProviders(<FollowingPage />);
    expect(await screen.findByText(/You aren't following anyone yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Followers" }));
    expect(await screen.findByText("Dee")).toBeInTheDocument();
    expect(screen.getByText("Follows you")).toBeInTheDocument();
  });

  it("finds readers by display name", async () => {
    api.following.mockResolvedValue({ items: [], next_cursor: null });
    api.search.mockResolvedValue([card("Maya Rao"), card("Mayank", { i_follow: true, notify: true })]);
    renderWithProviders(<FollowingPage />);
    await userEvent.click(screen.getByRole("tab", { name: "Find readers" }));
    await userEvent.type(screen.getByLabelText("Search readers by display name"), "may{enter}");
    expect(await screen.findByText("Maya Rao")).toBeInTheDocument();
    expect(api.search).toHaveBeenCalledWith("may");
    expect(screen.getByRole("button", { name: "Follow Maya Rao" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Unfollow Mayank" })).toBeInTheDocument();
  });

  it("asks a reader without a display name to choose one first", async () => {
    auth.name = null;
    api.following.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<FollowingPage />);
    expect(await screen.findByRole("link", { name: "Settings" })).toHaveAttribute("href", "/app/preferences#display-name");
  });
});

function Where() {
  return <p data-testid="where">{useLocation().pathname + useLocation().search}</p>;
}

describe("notifications", () => {
  const prefs = [{ kind: "follow_post", label: "New discussions from people you follow", description: "When someone you follow starts a discussion.", enabled: true, default: true }];

  beforeEach(() => {
    api.preferences.mockResolvedValue(prefs);
    api.markRead.mockResolvedValue({} as never);
    api.markAllRead.mockResolvedValue({} as never);
  });

  const page = () => renderWithProviders(<><Routes><Route path="/" element={<NotificationsPage />} /><Route path="/app/*" element={<Where />} /></Routes></>);

  it("describes each activity in a sentence, marks unread ones, and opens the right discussion", async () => {
    api.notifications.mockResolvedValue({
      items: [note("1"), note("2", { comment_id: "c2", link: "/app/discussion/p-2?comment=c2", read: true, post_title: "Second" })], next_cursor: null, unread: 1,
    });
    page();
    expect(await screen.findByText("Alex posted a new discussion about OpenAI's latest announcement")).toBeInTheDocument();
    expect(screen.getByText("Alex added a new contribution to the discussion about OpenAI's latest announcement")).toBeInTheDocument();
    expect(screen.getByText("“Is this the right call?”")).toBeInTheDocument();
    expect(screen.getAllByText("New")).toHaveLength(1); // only the unread one
    await userEvent.click(screen.getByText("Alex posted a new discussion about OpenAI's latest announcement"));
    await waitFor(() => expect(api.markRead).toHaveBeenCalledWith("1"));
    expect(await screen.findByTestId("where")).toHaveTextContent("/app/discussion/p-1");
  });

  it("marks everything read, and only offers it when something is unread", async () => {
    api.notifications.mockResolvedValue({ items: [note("1")], next_cursor: null, unread: 1 });
    page();
    const button = await screen.findByRole("button", { name: "Mark all as read" });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    await waitFor(() => expect(api.markAllRead).toHaveBeenCalled());
  });

  it("has a calm empty state, an unread filter and paging", async () => {
    api.notifications.mockImplementation(async (cursor, unreadOnly) => {
      if (unreadOnly) return { items: [], next_cursor: null, unread: 0 };
      return cursor ? { items: [note("3")], next_cursor: null, unread: 0 } : { items: [note("1", { read: true }), note("2", { read: true })], next_cursor: "more", unread: 0 };
    });
    page();
    await screen.findAllByText(/posted a new discussion/);
    await userEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(screen.getAllByText(/posted a new discussion/)).toHaveLength(3));
    await userEvent.click(screen.getByRole("radio", { name: "Unread" }));
    expect(await screen.findByText("You're all caught up.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark all as read" })).toBeDisabled();
  });

  it("lets the reader switch a category off", async () => {
    api.notifications.mockResolvedValue({ items: [], next_cursor: null, unread: 0 });
    api.setPreference.mockResolvedValue([{ ...prefs[0], enabled: false }]);
    page();
    const box = await screen.findByRole("checkbox", { name: "New discussions from people you follow" });
    expect(box).toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(api.setPreference).toHaveBeenCalledWith("follow_post", false));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "New discussions from people you follow" })).not.toBeChecked());
  });

  it("the header bell shows how many are unread, and nothing when none are", async () => {
    api.unread.mockResolvedValue(3);
    const { unmount } = renderWithProviders(<NotificationBell />);
    expect(await screen.findByTestId("unread-badge")).toHaveTextContent("3");
    expect(screen.getByRole("link", { name: "Notifications, 3 unread" })).toHaveAttribute("href", "/app/notifications");
    unmount();
    api.unread.mockResolvedValue(0);
    renderWithProviders(<NotificationBell />);
    await waitFor(() => expect(api.unread).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId("unread-badge")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Notifications" })).toBeInTheDocument();
  });
});

describe("profile editor", () => {
  it("saves a bio and an avatar colour, counting characters", async () => {
    api.setProfile.mockResolvedValue({ ...user, bio: "Hello", avatar_color: "forest" });
    renderWithProviders(<ProfileEditor />);
    await userEvent.type(screen.getByLabelText("Short bio (optional)"), "Hello");
    expect(screen.getByText("5/160")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "forest" }));
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(api.setProfile).toHaveBeenCalledWith("Hello", "forest"));
    expect(auth.setUser).toHaveBeenCalled();
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
  });

  it("asks for a display name first", () => {
    auth.name = null;
    renderWithProviders(<ProfileEditor />);
    expect(screen.getByText(/Choose a display name above first/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save profile" })).not.toBeInTheDocument();
  });
});

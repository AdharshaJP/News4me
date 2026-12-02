import { api } from "./api";
import type {
  ArticleDetail,
  ArticlePage,
  ArchiveDay,
  ArchiveMonth,
  AuthResponse,
  CommentPage,
  CountryInfo,
  FollowState,
  NotificationCategory,
  NotificationPage,
  ReaderCard,
  ReaderPage,
  ReaderProfile,
  DiscussionComment,
  DiscussionPost,
  DiscussionSort,
  PostSort,
  ReactionKind,
  FollowLevel,
  SavedDiscussionPage,
  DiscoverMode,
  DiscoverPeriod,
  DiscoverPage,
  FeedSort,
  Edition,
  InteractionType,
  Language,
  Personalization,
  PostPage,
  Preferences,
  FollowResult,
  ReadingBudget,
  ReportReason,
  ThreadDetail,
  ThreadSummary,
  User,
  WeeklyReport,
} from "../types";

export const authApi = {
  register: (b: { name: string; email: string; password: string; confirm_password: string }) =>
    api.post<AuthResponse>("/api/auth/register", b).then((r) => r.data),
  login: (b: { email: string; password: string }) => api.post<AuthResponse>("/api/auth/login", b).then((r) => r.data),
  logout: () => api.post("/api/auth/logout"),
  forgot: (email: string) => api.post("/api/auth/forgot-password", { email }),
  reset: (b: { token: string; password: string; confirm_password: string }) => api.post("/api/auth/reset-password", b),
  verify: (token: string) => api.post("/api/auth/verify-email", { token }),
  resendVerification: () => api.post("/api/auth/resend-verification"),
  providers: () => api.get<{ google: boolean }>("/api/auth/providers").then((r) => r.data),
};

export const editionApi = {
  today: (budget?: ReadingBudget, language?: Language) =>
    api.get<Edition>("/api/editions/today", { params: { budget, language } }).then((r) => r.data),
  regenerate: (budget?: ReadingBudget) =>
    api.post<Edition>("/api/editions/generate", { budget, force: true }).then((r) => r.data),
};

export const newsApi = {
  detail: (id: string) => api.get<ArticleDetail>(`/api/news/${id}`).then((r) => r.data),
  browse: (page = 1) => api.get<ArticlePage>("/api/news", { params: { page, page_size: 20 } }).then((r) => r.data),
  search: (q: string, page = 1, sort: "relevance" | "recent" = "relevance") =>
    api.get<ArticlePage>("/api/news/search", { params: { q, page, sort, page_size: 12 } }).then((r) => r.data),
};

export const savedApi = {
  list: (q?: string, page = 1) => api.get<ArticlePage>("/api/saved", { params: { q: q || undefined, page } }).then((r) => r.data),
  ids: () => api.get<string[]>("/api/saved/ids").then((r) => r.data),
  save: (id: string) => api.post(`/api/saved/${id}`),
  unsave: (id: string) => api.delete(`/api/saved/${id}`),
};

export const interactionApi = {
  record: (article_id: string, interaction_type: InteractionType, reading_duration?: number) =>
    api.post("/api/interactions", { article_id, interaction_type, reading_duration }),
};

export const prefApi = {
  get: () => api.get<Preferences>("/api/preferences").then((r) => r.data),
  put: (b: { topics: string[]; reading_budget?: ReadingBudget; complete_onboarding?: boolean }) =>
    api.put<Preferences>("/api/preferences", b).then((r) => r.data),
  addTopic: (topic: string) => api.post<Preferences>("/api/preferences/topics", { topic }).then((r) => r.data),
  removeTopic: (topic: string) => api.delete<Preferences>(`/api/preferences/topics/${encodeURIComponent(topic)}`).then((r) => r.data),
  setBudget: (reading_budget: ReadingBudget) =>
    api.put<Preferences>("/api/preferences/reading-budget", { reading_budget }).then((r) => r.data),
  personalization: () => api.get<Personalization>("/api/personalization").then((r) => r.data),
  reset: () => api.post<Personalization>("/api/personalization/reset").then((r) => r.data),
};

export const threadApi = {
  list: () => api.get<ThreadSummary[]>("/api/threads").then((r) => r.data),
  detail: (id: string) => api.get<ThreadDetail>(`/api/threads/${id}`).then((r) => r.data),
  articleIds: () => api.get<Record<string, string>>("/api/threads/article-ids").then((r) => r.data),
  follow: (b: { article_id?: string; query?: string }) => api.post<FollowResult>("/api/threads/follow", b).then((r) => r.data),
  unfollow: (id: string) => api.delete(`/api/threads/${id}/follow`),
};

export const userApi = {
  deleteAccount: (b: { password?: string; confirm_email?: string }) => api.post("/api/users/me/delete", b),
  setDisplayName: (display_name: string) => api.put<User>("/api/users/me/display-name", { display_name }).then((r) => r.data),
  setCountry: (country: string | null, region: string | null = null) =>
    api.put<User>("/api/users/me/country", { country, region }).then((r) => r.data),
  setLanguage: (language: Language) => api.put<User>("/api/users/me/language", { language }).then((r) => r.data),
};

export const archiveApi = {
  month: (month?: string) => api.get<ArchiveMonth>("/api/archive", { params: { month } }).then((r) => r.data),
  day: (date: string, opts: { budget?: number; version?: number; language?: Language } = {}) =>
    api.get<ArchiveDay>(`/api/archive/${date}`, { params: opts }).then((r) => r.data),
};

export const reportApi = {
  weekly: () => api.get<WeeklyReport>("/api/reports/weekly").then((r) => r.data),
};

const D = "/api/discussion";
export const discussionApi = {
  posts: (articleId: string, sort: PostSort, cursor?: string) =>
    api.get<PostPage>(`${D}/articles/${articleId}/posts`, { params: { sort, cursor } }).then((r) => r.data),
  post: (id: string) => api.get<DiscussionPost>(`${D}/posts/${id}`).then((r) => r.data),
  comments: (postId: string, sort: DiscussionSort, cursor?: string, focus?: string) =>
    api.get<CommentPage>(`${D}/posts/${postId}/comments`, { params: { sort, cursor, focus: cursor ? undefined : focus } }).then((r) => r.data),
  createPost: (articleId: string, b: { title: string; body: string }) => api.post<DiscussionPost>(`${D}/articles/${articleId}/posts`, b).then((r) => r.data),
  createComment: (postId: string, body: string, parent_id?: string | null) =>
    api.post<DiscussionComment>(`${D}/posts/${postId}/comments`, { body, parent_id: parent_id ?? null }).then((r) => r.data),
  editPost: (id: string, b: { title?: string; body?: string }) => api.patch<DiscussionPost>(`${D}/posts/${id}`, b).then((r) => r.data),
  editComment: (id: string, body: string) => api.patch<DiscussionComment>(`${D}/comments/${id}`, { body }).then((r) => r.data),
  deletePost: (id: string) => api.delete(`${D}/posts/${id}`),
  deleteComment: (id: string) => api.delete(`${D}/comments/${id}`),
  vote: (kind: "post" | "comment", id: string, value: -1 | 0 | 1) =>
    api.put<{ score: number; my_vote: number }>(`${D}/${kind}s/${id}/vote`, { value }).then((r) => r.data),
  report: (kind: "post" | "comment", id: string, b: { reason: ReportReason; note?: string }) => api.post(`${D}/${kind}s/${id}/report`, b),
  react: (kind: "post" | "comment", id: string, reaction: ReactionKind, on: boolean) =>
    api.put<{ reactions: Record<string, number>; my_reactions: ReactionKind[] }>(`${D}/${kind}s/${id}/reactions/${reaction}`, { on }).then((r) => r.data),
  bookmark: (kind: "post" | "comment", id: string, on: boolean) => api.put<{ bookmarked: boolean }>(`${D}/${kind}s/${id}/bookmark`, { on }).then((r) => r.data),
  bookmarks: (cursor?: string) => api.get<SavedDiscussionPage>(`${D}/bookmarks`, { params: { cursor } }).then((r) => r.data),
  followDiscussion: (id: string, level: FollowLevel | null) => api.put<{ follow_level: FollowLevel | null }>(`${D}/posts/${id}/follow`, { level }).then((r) => r.data),
};

export const geoApi = {
  countries: () => api.get<CountryInfo[]>("/api/geo/countries").then((r) => r.data),
};

export const socialApi = {
  profile: (name: string) => api.get<ReaderProfile>(`/api/readers/${encodeURIComponent(name)}`).then((r) => r.data),
  search: (q: string) => api.get<ReaderCard[]>("/api/readers/search", { params: { q } }).then((r) => r.data),
  follow: (name: string, notify = true) => api.put<FollowState>(`/api/readers/${encodeURIComponent(name)}/follow`, { notify }).then((r) => r.data),
  unfollow: (name: string) => api.delete<FollowState>(`/api/readers/${encodeURIComponent(name)}/follow`).then((r) => r.data),
  setNotify: (name: string, notify: boolean) => api.put<FollowState>(`/api/readers/${encodeURIComponent(name)}/notifications`, { notify }).then((r) => r.data),
  following: (cursor?: string, q?: string) => api.get<ReaderPage>("/api/me/following", { params: { cursor, q: q || undefined } }).then((r) => r.data),
  followers: (cursor?: string, q?: string) => api.get<ReaderPage>("/api/me/followers", { params: { cursor, q: q || undefined } }).then((r) => r.data),
  setProfile: (bio: string | null, avatar_color: string | null) => api.put<User>("/api/users/me/profile", { bio, avatar_color }).then((r) => r.data),
  notifications: (cursor?: string, unreadOnly = false) =>
    api.get<NotificationPage>("/api/notifications", { params: { cursor, unread_only: unreadOnly || undefined } }).then((r) => r.data),
  unread: () => api.get<{ unread: number }>("/api/notifications/unread-count").then((r) => r.data.unread),
  markRead: (id: string) => api.post(`/api/notifications/${id}/read`),
  markAllRead: () => api.post("/api/notifications/read-all"),
  preferences: () => api.get<NotificationCategory[]>("/api/notifications/preferences").then((r) => r.data),
  setPreference: (kind: string, enabled: boolean) => api.put<NotificationCategory[]>("/api/notifications/preferences", { kind, enabled }).then((r) => r.data),
};

export const discoverApi = {
  discussions: (p: { mode: DiscoverMode; period: DiscoverPeriod; category?: string; cursor?: string }) =>
    api.get<DiscoverPage>("/api/discover/discussions", { params: { mode: p.mode, period: p.period, category: p.category || undefined, cursor: p.cursor } }).then((r) => r.data),
  following: (sort: FeedSort, cursor?: string) => api.get<DiscoverPage>("/api/discover/following", { params: { sort, cursor } }).then((r) => r.data),
  categories: () => api.get<string[]>("/api/discover/categories").then((r) => r.data),
};

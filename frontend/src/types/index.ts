export type Language = "en" | "ta" | "hi";

export interface Appearance {
  theme: "classic" | "evening" | "sepia" | "modern" | "contrast";
  layout: "broadsheet" | "magazine" | "compact" | "reader";
  text_size: "small" | "medium" | "large";
}

export interface User {
  id: string;
  name: string;
  email: string;
  is_verified: boolean;
  needs_verification?: boolean; // must verify before doing anything others can see
  google_only?: boolean; // signs in with Google only
  onboarded: boolean;
  default_reading_budget: number;
  appearance: Appearance;
  language: Language;
  display_name: string | null;
  bio?: string | null;
  avatar_color?: string | null;
  country?: string | null; // null / absent = Global
  region?: string | null;
  is_admin: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ArticleBrief {
  id: string;
  title: string;
  description: string | null;
  source_name: string;
  url: string;
  image_url: string | null;
  category: string | null;
  published_at: string;
  coverage_count: number;
  title_language?: Language;
  original_title?: string | null;
}

export interface ArticleDetail extends ArticleBrief {
  author: string | null;
  ai_summary: string | null;
  summary_is_ai: boolean;
  topics: string[];
  reasons: string[];
  related: ArticleBrief[];
  other_coverage: { source_name: string; title: string; url: string }[];
  is_saved: boolean;
  reaction: "LIKE" | "DISLIKE" | null;
  thread: { id: string; title: string } | null;
  summary_language?: Language;
  summary_translated_by?: "ai" | "sample" | null;
  summary_translation_failed?: boolean;
}

export interface ArticlePage {
  items: ArticleBrief[];
  page: number;
  page_size: number;
  has_more: boolean;
  query?: string | null;
}

export type SectionKey = "MAIN_STORY" | "YOUR_INTERESTS" | "WHAT_CHANGED" | "QUICK_READS" | "BEYOND_YOUR_BUBBLE";

export interface WhatChanged {
  previous_article_id: string | null;
  previous_title: string | null;
  yesterday: string;
  today: string;
  new: string;
  still_unclear: string;
  ai_generated: boolean;
  thread_id?: string | null;
  thread_title?: string | null;
  language?: Language;
}

export interface Story {
  id: string;
  section: SectionKey;
  position: number;
  story_type: string | null;
  summary: string | null;
  why_it_matters: string | null;
  why_recommended: string | null;
  summary_source?: "publisher" | "ai" | null;
  summary_language?: Language;
  translated_by?: "ai" | "sample" | null;
  translation_failed?: boolean;
  reasons: string[];
  what_changed: WhatChanged | null;
  article: ArticleBrief;
  related: ArticleBrief[];
}

export interface Section {
  section: SectionKey;
  title: string;
  stories: Story[];
}

export interface Edition {
  scope?: string; // '' Global | 'IN' | 'IN:tamil-nadu'
  id: string;
  edition_date: string;
  reading_budget: number;
  generated_at: string;
  version: number;
  is_fallback: boolean;
  notice: string | null;
  language?: Language;
  translation_status?: "off" | "ok" | "partial" | "unavailable";
  story_count: number;
  sections: Section[];
}

export interface Interest {
  topic: string;
  score: number;
  source: "ONBOARDING" | "BEHAVIOR" | "MANUAL";
  trending_up: boolean;
}

export interface Preferences {
  interests: Interest[];
  available_topics: string[];
  reading_budget: number;
  onboarded: boolean;
}

export interface Personalization extends Preferences {
  recently_explored: string[];
  interactions_count: number;
}

export type InteractionType = "OPEN" | "READ" | "SAVE" | "LIKE" | "DISLIKE" | "SKIP" | "SHARE";
export type ReadingBudget = 2 | 5 | 10 | 20;

export interface ThreadNote {
  yesterday: string;
  today: string;
  new: string;
  still_unclear: string;
  ai_generated: boolean;
}

export interface ThreadSummary {
  id: string;
  title: string;
  last_updated: string;
  article_count: number;
  latest_article: ArticleBrief;
  open_questions: string[];
  has_new: boolean;
  followed_at: string;
}

export interface TimelineItem {
  article: ArticleBrief;
  note: ThreadNote | null;
  significant: boolean;
  is_new: boolean;
}

export interface ThreadDetail extends ThreadSummary {
  header: { article: ArticleBrief; note: ThreadNote } | null;
  timeline: TimelineItem[];
}

export interface FollowResult {
  thread: ThreadSummary;
  newly_followed: boolean;
  message: string;
}

export interface ArchiveDayEntry {
  date: string;
  budgets: number[];
  story_count: number;
  versions: number;
}

export interface ArchiveMonth {
  month: string;
  today: string;
  retention_days: number;
  days: ArchiveDayEntry[];
}

export interface ArchiveVersion {
  version: number;
  kind: "printed" | "reprint";
  generated_at: string;
}

export interface ArchiveLength {
  budget: number;
  label: string;
  versions: ArchiveVersion[];
}

export interface ArchiveDay {
  date: string;
  budget: number;
  version: number;
  kind: "printed" | "reprint";
  retention_days: number;
  available: ArchiveLength[];
  edition: Edition;
}

export interface WeeklyReport {
  period_start: string;
  period_end: string;
  status: "ok" | "not_enough";
  opened: number;
  min_required: number;
  message: string | null;
  reading: { headline: string; topics: { topic: string; count: number; amount: string }[] } | null;
  shifts: { headline: string; items: { topic: string; direction: "more" | "less" | "new" | "dropped"; this_week: number; last_week: number; text: string }[] } | null;
  edition: {
    headline: string;
    editions: number;
    stories: number;
    drivers: { kind: string; count: number; text: string }[];
    followed_topics: string[];
  } | null;
  sources: { headline: string; outlets: number; verdict: "wide" | "balanced" | "narrow"; top: { name: string; count: number }[] } | null;
  blind_spots: {
    headline: string;
    note: string;
    items: { topic: string; shown: number; opened: number; text: string; examples: { id: string; title: string; source_name: string }[] }[];
  } | null;
}

export type DiscussionSort = "relevant" | "new" | "top";
export type PostSort = DiscussionSort | "replied" | "active"; // posts under a story can also be ordered by replies and by recent activity
export type ReactionKind = "insightful" | "helpful" | "interesting";
export type FollowLevel = "all" | "important";

/** What readers have done with a post or comment besides voting. Counts only; never who. */
export interface Engagement {
  reactions?: Partial<Record<ReactionKind, number>>;
  my_reactions?: ReactionKind[];
  bookmarked?: boolean;
  mentions?: string[]; // public display names of readers named with @
}
export type ItemStatus = "ok" | "deleted" | "hidden" | "removed";
export type ReportReason = "spam" | "abusive" | "misleading" | "off_topic" | "other";

export interface DiscussionAuthor {
  name: string;
  is_you: boolean;
  avatar?: AvatarOut | null;
  i_follow?: boolean;
}

export interface DiscussionPost extends Engagement {
  follow_level?: FollowLevel | null;
  last_activity_at?: string | null;
  id: string;
  article_id: string;
  title: string | null;
  body: string | null;
  author: DiscussionAuthor | null;
  created_at: string;
  edited_at: string | null;
  status: ItemStatus;
  score: number;
  my_vote: number;
  comment_count: number;
  is_mine: boolean;
  pending?: boolean; // shown at once, still being saved
}

export interface DiscussionComment extends Engagement {
  id: string;
  post_id: string;
  parent_id: string | null;
  depth: number;
  body: string | null;
  author: DiscussionAuthor | null;
  created_at: string;
  edited_at: string | null;
  status: ItemStatus;
  score: number;
  my_vote: number;
  is_mine: boolean;
  can_reply: boolean;
  replies: DiscussionComment[];
  pending?: boolean;
}

export interface PostPage {
  items: DiscussionPost[];
  next_cursor: string | null;
  total: number;
}

export interface CommentPage {
  items: DiscussionComment[];
  next_cursor: string | null;
  total: number;
}

export interface CountryInfo {
  code: string;
  name: string;
  regions: { slug: string; name: string }[];
}

export interface AvatarOut {
  initial: string;
  color: string;
}

export interface ReaderCard {
  name: string;
  avatar: AvatarOut;
  bio: string | null;
  is_you: boolean;
  i_follow: boolean;
  notify: boolean | null;
  follows_me: boolean;
}

export interface ReaderPage {
  items: ReaderCard[];
  next_cursor: string | null;
}

export interface ProfileActivity {
  kind: "post" | "comment";
  post_id: string;
  comment_id: string | null;
  text: string;
  story_title: string;
  created_at: string;
  score: number;
  replies: number;
}

export interface ReaderProfile {
  name: string;
  avatar: AvatarOut;
  bio: string | null;
  joined: string;
  followers: number;
  following: number;
  posts: number;
  is_you: boolean;
  i_follow: boolean;
  notify: boolean | null;
  follows_me: boolean;
  mutual: { count: number; names: string[] };
  recent: ProfileActivity[];
}

export interface FollowState {
  name: string;
  i_follow: boolean;
  notify: boolean | null;
  followers: number;
}

export interface AppNotification {
  id: string;
  kind: string;
  actor: ReaderCard | null;
  story_title: string;
  post_id: string;
  post_title: string;
  comment_id: string | null;
  created_at: string;
  read: boolean;
  link: string;
}

export interface NotificationPage {
  items: AppNotification[];
  next_cursor: string | null;
  unread: number;
}

export interface NotificationCategory {
  kind: string;
  label: string;
  description: string;
  enabled: boolean;
  default: boolean;
}

export interface SavedDiscussionItem {
  id: string;
  kind: "post" | "comment";
  post_id: string;
  comment_id: string | null;
  post_title: string;
  story_title: string;
  text: string;
  author: string | null;
  created_at: string;
  link: string;
}

export interface SavedDiscussionPage {
  items: SavedDiscussionItem[];
  next_cursor: string | null;
}

export type DiscoverMode = "trending" | "top" | "active" | "discussed";
export type DiscoverPeriod = "day" | "week" | "month";
export type FeedSort = "latest" | "active" | "relevant";

export interface DiscoverItem {
  post: DiscussionPost;
  story_title: string;
  category: string | null;
  why: string[]; // Following feed: the people you follow who took part
}

export interface DiscoverPage {
  items: DiscoverItem[];
  next_cursor: string | null;
}

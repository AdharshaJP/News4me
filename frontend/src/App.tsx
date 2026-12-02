import { DiscoverPage } from "./pages/DiscoverPage";
import { FollowingPage, NotificationsPage, ReaderProfilePage } from "./pages/SocialPages";
import { Route, Routes } from "react-router-dom";
import { GuestRoute, ProtectedRoute } from "./components/ProtectedRoute";
import { AppLayout, AuthLayout, PublicLayout } from "./layouts/layouts";
import { ArchiveDayPage, ArchivePage } from "./pages/ArchivePages";
import { ArticlePage } from "./pages/ArticlePage";
import { DiscussionPostPage } from "./pages/DiscussionPostPage";
import { ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage, VerifyEmailPage } from "./pages/AuthPages";
import { LandingPage } from "./pages/LandingPage";
import { PrivacyPage, TermsPage } from "./pages/LegalPages";
import { NewspaperPage } from "./pages/NewspaperPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { NotFoundPage, PreferencesPage, ProfilePage } from "./pages/ProfilePages";
import { ReportPage } from "./pages/ReportPage";
import { SavedPage } from "./pages/SavedPage";
import { SearchPage } from "./pages/SearchPage";
import { ThreadPage, ThreadsPage } from "./pages/ThreadPages";

export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route path="/" element={<LandingPage />} />
        <Route path="/privacy" element={<PrivacyPage />} />
        <Route path="/terms" element={<TermsPage />} />
      </Route>

      <Route element={<AuthLayout />}>
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route element={<ProtectedRoute requireOnboarded={false} />}>
          <Route path="/onboarding" element={<OnboardingPage />} />
        </Route>
      </Route>

      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route path="/app" element={<NewspaperPage />} />
          <Route path="/app/search" element={<SearchPage />} />
          <Route path="/app/article/:id" element={<ArticlePage />} />
          <Route path="/app/archive" element={<ArchivePage />} />
          <Route path="/app/archive/:date" element={<ArchiveDayPage />} />
          <Route path="/app/discussion/:postId" element={<DiscussionPostPage />} />
          <Route path="/app/readers/:name" element={<ReaderProfilePage />} />
          <Route path="/app/discover" element={<DiscoverPage />} />
          <Route path="/app/following" element={<FollowingPage />} />
          <Route path="/app/notifications" element={<NotificationsPage />} />
          <Route path="/app/threads" element={<ThreadsPage />} />
          <Route path="/app/threads/:id" element={<ThreadPage />} />
          <Route path="/app/report" element={<ReportPage />} />
          <Route path="/app/saved" element={<SavedPage />} />
          <Route path="/app/profile" element={<ProfilePage />} />
          <Route path="/app/preferences" element={<PreferencesPage />} />
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

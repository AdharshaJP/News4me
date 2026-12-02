import { Archive, BarChart3, Bookmark, Compass, LogOut, Users, Newspaper, Route as RouteIcon, Search, SlidersHorizontal, UserRound } from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { LanguageSwitch } from "../components/LanguageSwitch";
import { VerifyBanner } from "../components/account";
import { NotificationBell } from "../pages/SocialPages";
import { useT } from "../i18n";

export function Wordmark({ size = "md" }: { size?: "md" | "lg" }) {
  const t = useT();
  return (
    <Link to="/" className={`font-serif font-black tracking-masthead text-ink ${size === "lg" ? "text-4xl" : "text-xl"}`} aria-label={t("News4me home")}>
      NEWS<span className="text-accent">4</span>ME
    </Link>
  );
}

export function PublicLayout() {
  const t = useT();
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-rule">
        <div className="mx-auto flex max-w-page items-center justify-between px-4 py-4 sm:px-6">
          <Wordmark />
          <nav className="flex items-center gap-5 text-sm">
            <LanguageSwitch />
            <Link to="/login" className="text-ink-soft hover:text-ink">
              {t("Sign in")}
            </Link>
            <Link to="/register" className="btn !px-4 !py-2">
              {t("Get started")}
            </Link>
          </nav>
        </div>
      </header>
      <main className="flex-1">
        <Outlet />
      </main>
      <Footer />
    </div>
  );
}

/** Minimal frame for auth screens. */
export function AuthLayout() {
  const t = useT();
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-rule py-5 text-center">
        <div className="mx-auto flex max-w-md justify-end px-4 text-sm">
          <LanguageSwitch />
        </div>
        <Wordmark size="lg" />
        <p className="label mt-1">{t("The news that matters to you.")}</p>
      </header>
      <main className="mx-auto w-full max-w-md flex-1 px-4 py-10 sm:py-14">
        <Outlet />
      </main>
      <Footer />
    </div>
  );
}

function Footer() {
  const t = useT();
  return (
    <footer className="border-t border-rule py-6 text-center text-xs text-ink-mute">
      <p>© {new Date().getFullYear()} News4me. {t("Summaries are AI-assisted; every story links to its original publisher.")}</p>
      <p className="mt-2 flex justify-center gap-4">
        <Link to="/privacy" className="underline underline-offset-4 hover:text-accent">
          {t("Privacy")}
        </Link>
        <Link to="/terms" className="underline underline-offset-4 hover:text-accent">
          {t("Terms")}
        </Link>
      </p>
    </footer>
  );
}

const navItems: { to: string; label: string; icon: typeof Archive; end?: boolean; desktopOnly?: boolean }[] = [
  { to: "/app", label: "Today's Edition", icon: Newspaper, end: true },
  { to: "/app/search", label: "Search", icon: Search },
  { to: "/app/threads", label: "Threads", icon: RouteIcon },
  { to: "/app/archive", label: "Archive", icon: Archive, desktopOnly: true },
  { to: "/app/report", label: "Report", icon: BarChart3, desktopOnly: true },
  { to: "/app/saved", label: "Saved", icon: Bookmark },
  { to: "/app/discover", label: "Discover", icon: Compass },
  { to: "/app/following", label: "People", icon: Users, desktopOnly: true },
  { to: "/app/profile", label: "Profile", icon: UserRound },
  { to: "/app/preferences", label: "Settings", icon: SlidersHorizontal },
];

export function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const t = useT();
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-ink bg-paper/95 backdrop-blur">
        <div className="mx-auto flex max-w-page items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Wordmark />
          <nav aria-label={t("Main")} className="hidden items-center gap-1 md:flex">
            {navItems.map(({ to, label, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => `px-3 py-1.5 text-sm ${isActive ? "border-b-2 border-accent font-semibold text-ink" : "text-ink-soft hover:text-ink"}`}>
                {t(label)}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-3 text-sm">
            <NotificationBell />
            <span className="hidden text-ink-mute lg:inline">{user?.name}</span>
            <button
              className="inline-flex items-center gap-1.5 text-ink-soft hover:text-accent"
              onClick={async () => {
                await logout();
                navigate("/");
              }}
            >
              <LogOut className="h-4 w-4" aria-hidden /> {t("Sign out")}
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-page flex-1 px-4 pb-24 pt-8 sm:px-6 md:pb-12">
        <VerifyBanner />
        <Outlet />
      </main>
      <nav aria-label={t("Main mobile")} className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-6 border-t border-ink bg-paper md:hidden">
        {navItems.filter((n) => !n.desktopOnly).map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex flex-col items-center gap-0.5 py-2 text-[0.6rem] ${isActive ? "font-semibold text-accent" : "text-ink-mute"}`}>
            <Icon className="h-5 w-5" aria-hidden />
            {label === "Today's Edition" ? t("Edition") : t(label)}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

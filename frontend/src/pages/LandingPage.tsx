import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { Masthead } from "../components/Masthead";
import { useDateLine, useT } from "../i18n";

const FEATURES = [
  { title: "Personalized", body: "Your newspaper learns what you care about, gradually, and you stay in control of it." },
  { title: "AI Curated", body: "Relevant stories are summarized and organized, always linking back to the original publisher." },
  { title: "Your Time", body: "Choose a 2, 5, 10 or 20 minute edition. Every edition has a beginning and an end." },
  { title: "Beyond Your Bubble", body: "Discover important stories outside your usual interests, clearly labeled and easy to skip." },
];

export function LandingPage() {
  const { user } = useAuth();
  const t = useT();
  const dateLine = useDateLine();
  const cta = user ? { to: "/app", label: "Open today's edition" } : { to: "/register", label: "Get Started" };
  return (
    <>
      <section className="mx-auto max-w-page px-4 pb-16 pt-14 text-center sm:px-6 sm:pt-20">
        <Masthead date={new Date().toISOString().slice(0, 10)} large>
          <p className="label mt-4">{dateLine(new Date().toISOString().slice(0, 10))}</p>
          <p className="mt-6 font-serif text-3xl italic sm:text-4xl">{t("The news that matters to you.")}</p>
        </Masthead>
        <p className="mx-auto mt-5 max-w-lg text-lg text-ink-soft">{t("Your own personalized newspaper, generated every day.")}</p>
        <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link to={cta.to} className="btn !px-8 !py-3">
            {t(cta.label)}
          </Link>
          {!user && (
            <Link to="/login" className="btn-ghost !px-8 !py-3">
              {t("Sign In")}
            </Link>
          )}
        </div>
      </section>

      <section className="border-y-2 border-ink bg-paper-deep">
        <div className="mx-auto grid max-w-page gap-px px-4 py-12 sm:grid-cols-2 sm:px-6 lg:grid-cols-4 lg:gap-0 [&>*]:px-0 lg:[&>*]:px-7 lg:[&>*:not(:first-child)]:border-l lg:[&>*]:border-rule lg:[&>*:first-child]:pl-0">
          {FEATURES.map((f) => (
            <div key={f.title} className="py-5">
              <h2 className="font-serif text-2xl font-bold">{t(f.title)}</h2>
              <p className="mt-2 font-text text-[0.9375rem] leading-relaxed text-ink-soft">{t(f.body)}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-page px-4 py-16 sm:px-6">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="font-serif text-3xl font-bold">{t("Not an endless feed.")}</h2>
          <p className="mt-3 text-ink-soft">
            {t("Open News4me and you get one finished paper: a main story, the topics you follow, what changed in stories you've read, quick reads, and one important story from beyond your bubble. Then it ends, and you get on with your day.")}
          </p>
        </div>
      </section>
    </>
  );
}

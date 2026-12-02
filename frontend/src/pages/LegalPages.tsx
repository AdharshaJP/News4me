import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useT } from "../i18n";

/**
 * Privacy notice and terms. They describe what the software actually does; if that changes, change these too.
 * They are drafts for the operator and a lawyer to complete, and are published in English only until a translation is reviewed.
 */
const UPDATED = "2 December 2026";

function operator() {
  const name = (import.meta.env.VITE_OPERATOR_NAME as string | undefined)?.trim();
  const email = (import.meta.env.VITE_CONTACT_EMAIL as string | undefined)?.trim();
  return { name: name || "the operator of this News4me service", email, complete: Boolean(name && email) };
}

function Contact() {
  const { email } = operator();
  return email ? (
    <a href={`mailto:${email}`} className="underline underline-offset-4">
      {email}
    </a>
  ) : (
    <strong>[contact address not yet set]</strong>
  );
}

function Page({ title, children }: { title: string; children: ReactNode }) {
  const t = useT();
  const { complete } = operator();
  return (
    <article lang="en" className="mx-auto max-w-2xl px-4 py-10">
      <h1 className="font-serif text-4xl font-black">{t(title)}</h1>
      <p className="label mt-2">Last updated {UPDATED}</p>
      {!complete && (
        <p role="note" className="mt-4 border border-accent px-3 py-2 text-sm">
          Draft: the operator's name and contact address have not been filled in, and this text has not had legal review.
        </p>
      )}
      <div className="mt-6 space-y-4 font-text leading-relaxed [&_h2]:mt-8 [&_h2]:font-serif [&_h2]:text-xl [&_h2]:font-bold [&_ul]:list-disc [&_ul]:space-y-1 [&_ul]:pl-6">{children}</div>
      <p className="mt-10 flex gap-4 text-sm">
        <Link to="/privacy" className="underline underline-offset-4">
          {t("Privacy")}
        </Link>
        <Link to="/terms" className="underline underline-offset-4">
          {t("Terms")}
        </Link>
      </p>
    </article>
  );
}

export function PrivacyPage() {
  const { name } = operator();
  return (
    <Page title="Privacy">
      <p>This notice explains what News4me, run by {name}, keeps about you and why.</p>
      <h2>What we keep</h2>
      <ul>
        <li>Your account: name, email address, and a one-way hash of your password (never the password itself). With Google sign-in we receive your name and verified email.</li>
        <li>Your choices: topics, reading length, language, country, appearance.</li>
        <li>What you do here: stories opened, read, saved, liked or skipped, stories you follow, and your past editions. We use this to arrange your paper and your weekly report.</li>
        <li>Community activity, if you take part: display name, bio, posts, replies, votes, reactions, reports, who you follow, saved discussions and notifications.</li>
        <li>Technical records such as request times and errors, used to keep the service secure and working.</li>
      </ul>
      <h2>What others can see</h2>
      <p>Only your display name, its drawn avatar, your bio, the month you joined, counts, and what you post publicly. Your email address, account name, reading history, saved items and lists of who you follow are not shown to other readers.</p>
      <h2>Cookies and your browser</h2>
      <p>We use one cookie to keep you signed in, and your browser may remember display choices. We do not use advertising or tracking cookies.</p>
      <h2>Who else handles data</h2>
      <ul>
        <li>Our hosting, database and email providers process data on our behalf.</li>
        <li>AI providers receive article text to summarise and translate it, and the words you search for or follow so related stories can be found.</li>
        <li>Pictures in stories load from publishers' own servers, which see your network address. Links take you to their sites, under their policies.</li>
      </ul>
      <h2>How long we keep it</h2>
      <p>Past editions are kept for about 90 days and notifications for about 60. Reading history is kept until you reset what we've learned or delete your account. Backups made by our providers expire on their own schedule.</p>
      <h2>Your choices</h2>
      <p>You can change your preferences, reset what we've learned, and delete your account in Settings. Deleting it removes your account and activity and erases your words in discussions; replies written by others remain. To ask for a copy or a correction of your data, or to complain, write to <Contact />. Depending on where you live you may also complain to your data protection authority.</p>
    </Page>
  );
}

export function TermsPage() {
  const { name } = operator();
  return (
    <Page title="Terms">
      <p>By creating an account you agree to these terms with {name}. If you do not agree, please do not use the service.</p>
      <h2>Your account</h2>
      <p>Give a real email address, keep your password to yourself, and tell us if you think someone else is using your account. You must be old enough to agree to these terms where you live.</p>
      <h2>News and summaries</h2>
      <p>Stories belong to their publishers, and each links to the original. Summaries and translations are produced with AI and can be wrong or incomplete. Check the original before relying on anything, and do not treat any of it as professional advice.</p>
      <h2>What you post</h2>
      <p>You are responsible for your words, and you keep your rights in them. You allow us to store and show them as part of the service. Do not post anything unlawful, abusive, hateful, deceptive or private to someone else, do not infringe others' rights, and do not spam or try to manipulate rankings.</p>
      <h2>Moderation and complaints</h2>
      <p>Readers can report posts. Reported items may be hidden while they are reviewed, and we may remove content or close accounts that break these terms. To report unlawful content or a rights problem, or to dispute a decision, write to <Contact />.</p>
      <h2>The service</h2>
      <p>We try to keep News4me working but cannot promise it always will, and we may change or end features. Nothing here limits rights the law gives you.</p>
      <h2>Ending</h2>
      <p>You can delete your account at any time in Settings.</p>
    </Page>
  );
}

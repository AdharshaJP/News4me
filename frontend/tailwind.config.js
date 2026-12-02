/** @type {import('tailwindcss').Config} */
// All colours/fonts come from CSS variables (see index.css) so the reader can switch whole-newspaper themes.
const c = (name) => `rgb(var(--${name}) / <alpha-value>)`;
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: { DEFAULT: c("paper"), deep: c("paper-deep"), edge: c("paper-edge") },
        surface: c("surface"),
        ink: { DEFAULT: c("ink"), soft: c("ink-soft"), mute: c("ink-mute") },
        rule: c("rule"),
        accent: { DEFAULT: c("accent"), dark: c("accent-dark"), tint: c("accent-tint") },
      },
      fontFamily: {
        serif: ["var(--font-headline)"],
        text: ["var(--font-body)"],
        sans: ['"Archivo"', "var(--font-indic-sans)", "system-ui", "sans-serif"],
      },
      letterSpacing: { masthead: "0.08em", label: "0.14em" },
      maxWidth: { page: "1180px", reading: "680px" },
    },
  },
  plugins: [],
};

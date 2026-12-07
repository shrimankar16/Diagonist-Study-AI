// Design tokens for the "patient chart" look: cool paper, deep ink, one teal accent,
// and three triage colours that are reserved for Weak / Medium / Strong.
/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#F4F6F3",
        card: "#FFFFFF",
        ink: "#12262B",
        muted: "#5B6F73",
        rule: "#D5DDD8",
        accent: { DEFAULT: "#0F6B73", dark: "#0A4F56", soft: "#E1F0EF" },
        weak: { DEFAULT: "#B42318", soft: "#FCE9E7" },
        medium: { DEFAULT: "#A16207", soft: "#FBF1D9" },
        strong: { DEFAULT: "#1E7B4A", soft: "#E2F3E9" },
      },
      fontFamily: {
        serif: ['"Newsreader"', "Georgia", "serif"],
        sans: ['"Public Sans"', "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

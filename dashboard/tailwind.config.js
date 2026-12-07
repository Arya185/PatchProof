// PatchProof Obsidian: neutral graphite palette. Existing slate/sky/violet/emerald utilities are remapped
// so semantic colors (success/danger/warning) stay meaningful and teal is reserved for accent use.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"], mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"] },
      colors: {
        slate: { 100: "#E5E5E5", 200: "#D4D4D4", 300: "#BDBDBD", 400: "#A3A3A3", 500: "#8C8C8C", 600: "#444", 700: "#2e2e2e", 800: "#262626", 900: "#181818", 950: "#101010" },
        sky: { 300: "#5EEAD4", 400: "#2DD4BF", 500: "#2DD4BF" },
        violet: { 300: "#BDBDBD", 400: "#A3A3A3", 500: "#A3A3A3" },
        emerald: { 300: "#4ADE80", 400: "#4ADE80", 500: "#4ADE80" },
        rose: { 300: "#F87171", 400: "#F87171", 500: "#F87171" },
        amber: { 200: "#FBBF24", 300: "#FBBF24", 500: "#FBBF24" },
        accent: "#2DD4BF",
      },
    },
  },
  plugins: [],
};

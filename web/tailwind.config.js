/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        panel: "#181a20",
        panelSoft: "#1f222b",
        border: "#2a2e38",
        ink: "#e5e7eb",
        mute: "#9ca3af",
        accent: "#a855f7",
        accentDim: "#7e22ce",
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

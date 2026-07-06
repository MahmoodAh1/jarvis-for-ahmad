/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // Liquid Glass — deep indigo/violet with a gold accent.
        ink: {
          950: "#0a0a1a",
          900: "#0f0f23",
          850: "#14142e",
          800: "#1a1a38",
          700: "#27273b",
        },
        primary: { DEFAULT: "#6366f1", deep: "#1e1b4b", 600: "#4f46e5" },
        accent: { DEFAULT: "#eab308", soft: "#ca8a04" },
        glass: "rgba(255,255,255,0.06)",
        "glass-border": "rgba(255,255,255,0.10)",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      backdropBlur: { xs: "2px", "3xl": "40px" },
      boxShadow: {
        glow: "0 0 40px -8px rgba(99,102,241,0.5)",
        "glow-lg": "0 0 80px -10px rgba(99,102,241,0.55)",
        orb: "0 8px 32px rgba(79,70,229,0.45), inset 0 1px 1px rgba(255,255,255,0.25)",
      },
      keyframes: {
        float: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-6px)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
      animation: {
        float: "float 4s ease-in-out infinite",
        shimmer: "shimmer 2.2s linear infinite",
      },
    },
  },
  plugins: [],
};

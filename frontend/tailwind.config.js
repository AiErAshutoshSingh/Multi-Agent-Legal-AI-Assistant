/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "Fira Code", "monospace"],
      },
      colors: {
        // Primary brand: deep indigo to violet
        primary: {
          50:  "#eef2ff",
          100: "#e0e7ff",
          200: "#c7d2fe",
          300: "#a5b4fc",
          400: "#818cf8",
          500: "#6366f1",
          600: "#4f46e5",
          700: "#4338ca",
          800: "#3730a3",
          900: "#312e81",
          950: "#1e1b4b",
        },
        // Accent: electric violet
        accent: {
          50:  "#faf5ff",
          100: "#f3e8ff",
          200: "#e9d5ff",
          300: "#d8b4fe",
          400: "#c084fc",
          500: "#a855f7",
          600: "#9333ea",
          700: "#7e22ce",
          800: "#6b21a8",
          900: "#581c87",
        },
        // Dark surface colors
        surface: {
          900: "#0a0a0f",
          800: "#0d0d14",
          700: "#111119",
          600: "#16161f",
          500: "#1a1a26",
          400: "#1f1f2e",
          300: "#252535",
          200: "#2d2d42",
          100: "#3a3a52",
        },
        // Semantic colors
        success: "#10b981",
        warning: "#f59e0b",
        error:   "#ef4444",
        info:    "#3b82f6",
      },
      backgroundImage: {
        "aurora": "linear-gradient(135deg, #0d0d14 0%, #12103a 30%, #0d1a2e 60%, #0a0a0f 100%)",
        "glow-primary": "radial-gradient(ellipse at top, rgba(99,102,241,0.15) 0%, transparent 70%)",
        "glow-accent": "radial-gradient(ellipse at bottom right, rgba(168,85,247,0.1) 0%, transparent 60%)",
        "card-gradient": "linear-gradient(135deg, rgba(255,255,255,0.05) 0%, rgba(255,255,255,0.02) 100%)",
        "hero-gradient": "linear-gradient(135deg, #0a0a0f 0%, #0d0d22 50%, #0a0a14 100%)",
      },
      animation: {
        "fade-in":       "fadeIn 0.5s ease-out",
        "fade-up":       "fadeUp 0.5s ease-out",
        "slide-in":      "slideIn 0.3s ease-out",
        "pulse-slow":    "pulse 4s cubic-bezier(0.4,0,0.6,1) infinite",
        "float":         "float 6s ease-in-out infinite",
        "glow":          "glow 2s ease-in-out infinite alternate",
        "typing":        "typing 1.2s steps(3) infinite",
        "shimmer":       "shimmer 2s linear infinite",
        "aurora":        "aurora 8s ease-in-out infinite",
      },
      keyframes: {
        fadeIn:  { from: { opacity: 0 }, to: { opacity: 1 } },
        fadeUp:  { from: { opacity: 0, transform: "translateY(20px)" }, to: { opacity: 1, transform: "translateY(0)" } },
        slideIn: { from: { transform: "translateX(-20px)", opacity: 0 }, to: { transform: "translateX(0)", opacity: 1 } },
        float:   {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%":      { transform: "translateY(-10px)" },
        },
        glow: {
          from: { boxShadow: "0 0 20px rgba(99,102,241,0.3)" },
          to:   { boxShadow: "0 0 40px rgba(168,85,247,0.5), 0 0 80px rgba(99,102,241,0.2)" },
        },
        typing: {
          "0%, 100%": { opacity: 1 },
          "50%":      { opacity: 0 },
        },
        shimmer: {
          "0%":   { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
        aurora: {
          "0%, 100%": { opacity: 0.5, transform: "scale(1) rotate(0deg)" },
          "33%":      { opacity: 0.8, transform: "scale(1.05) rotate(120deg)" },
          "66%":      { opacity: 0.6, transform: "scale(0.95) rotate(240deg)" },
        },
      },
      backdropBlur: {
        xs: "2px",
      },
      boxShadow: {
        "glow-sm":  "0 0 10px rgba(99,102,241,0.2)",
        "glow-md":  "0 0 20px rgba(99,102,241,0.3), 0 0 40px rgba(168,85,247,0.1)",
        "glow-lg":  "0 0 40px rgba(99,102,241,0.4), 0 0 80px rgba(168,85,247,0.15)",
        "card":     "0 4px 24px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.06)",
        "card-hover": "0 8px 40px rgba(0,0,0,0.5), inset 0 1px 0 rgba(255,255,255,0.1)",
      },
    },
  },
  plugins: [require("@tailwindcss/typography")],
};

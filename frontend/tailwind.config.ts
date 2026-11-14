import type { Config } from "tailwindcss";
export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: { 50: "#f2f5fa", 100: "#e3e9f3", 200: "#c4d0e4", 300: "#93a6c8", 400: "#5f78a6", 500: "#3d5788", 600: "#2b416d", 700: "#1f3157", 800: "#162545", 900: "#0e1a33", 950: "#091226" },
        teal: { 50: "#effcf9", 100: "#c9f5ec", 200: "#94eadb", 300: "#57d8c5", 400: "#25bfac", 500: "#0f9f8f", 600: "#0a8176", 700: "#0c6760", 800: "#0f524e", 900: "#114441" },
      },
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"] },
      boxShadow: { card: "0 1px 2px rgba(14,26,51,.06), 0 1px 3px rgba(14,26,51,.08)" },
    },
  },
  plugins: [],
} satisfies Config;

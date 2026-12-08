/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          '"Geist"',
          '"Geist Sans"',
          "-apple-system",
          "BlinkMacSystemFont",
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
          "sans-serif",
        ],
      },
      colors: {
        ink: {
          primary: "#181818",
          secondary: "#6A6A6A",
        },
        surface: {
          page: "#F5F5F7",
          card: "#FFFFFF",
          subtle: "#F2F2F4",
        },
        accent: {
          DEFAULT: "#E02424",
          hover: "#C81E1E",
          muted: "#F3B6B6",
        },
      },
    },
  },
  plugins: [],
};

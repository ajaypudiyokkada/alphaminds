/** Tailwind build for the staff portal and the legacy dark pages (login, contact, athlete). */
module.exports = {
  content: [
    "../templates/**/*.html",
    "../../templates/**/*.html",
    "../../core/static/portal/js/*.js",
  ],
  theme: {
    extend: {
      colors: {
        am: {
          bg: "#0c0d11",
          surface: "#13141c",
          alt: "#1a1b25",
          border: "#1e2030",
          cyan: "#06c8d4",
          indigo: "#6366f1",
          violet: "#8b2fc9",
          muted: "#8a8b9e",
          dim: "#4a4b5e",
        },
        portal: { bg: "#f6f7fb" },
      },
    },
  },
  plugins: [],
};

/* =====================================================================
 * Tailwind Dynamic Configuration & Theme Manager
 * Supports Dark Mode (Telemetry/Cyberpunk) & Light Mode (Alexandria)
 * ===================================================================== */

(function () {
  // 1. Retrieve saved theme preference from browser storage (defaults to 'dark')
  const savedTheme = localStorage.getItem("theme") || "dark";
  
  // 2. Apply or remove the 'dark' CSS class on the root html element immediately
  if (savedTheme === "dark") {
    document.documentElement.classList.add("dark");
  } else {
    document.documentElement.classList.remove("dark");
  }

  // 3. Define the Dark Mode color palette (Telemetry / Cyberpunk)
  const darkColors = {
    primary: "#dbfcff",
    secondary: "#b4c5ff",
    background: "#0f131c",
    "error-container": "#93000a",
    "inverse-on-surface": "#2c303a",
    "surface-bright": "#353943",
    "on-secondary": "#002a78",
    "on-secondary-container": "#cdd7ff",
    "on-primary-fixed-variant": "#004f54",
    "surface-variant": "#31353f",
    "secondary-container": "#0053db",
    "surface-tint": "#00dbe9",
    outline: "#849495",
    "surface-container-lowest": "#0a0e17",
    "surface-dim": "#0f131c",
    "on-error": "#690005",
    surface: "#0f131c",
    error: "#ffb4ab",
    "on-surface-variant": "#b9cacb",
    "on-primary": "#00363a",
    "surface-container-highest": "#31353f",
    "surface-container-low": "#181b25",
    "on-background": "#dfe2ef",
    "surface-container": "#1c1f29",
    "primary-fixed-dim": "#00dbe9",
    "on-primary-container": "#006970",
    "on-error-container": "#ffdad6",
    "on-tertiary-fixed": "#002113",
    "inverse-primary": "#006970",
    tertiary: "#d8ffe7",
    "on-tertiary": "#d8ffe7",
    "inverse-surface": "#dfe2ef",
    "on-primary-fixed": "#002022",
    "on-secondary-fixed-variant": "#003ea8",
    "on-tertiary-fixed-variant": "#005236",
    "secondary-fixed": "#dbe1ff",
    "on-tertiary-container": "#6ffbbe",
    "on-surface": "#dfe2ef",
    "tertiary-fixed": "#6ffbbe",
    "on-secondary-fixed": "#00174b",
    "surface-container-high": "#262a34",
    "tertiary-fixed-dim": "#4edea3",
    "tertiary-container": "#005236",
    "outline-variant": "#3b494b",
    "secondary-fixed-dim": "#b4c5ff",
    "primary-fixed": "#7df4ff",
    "primary-container": "#00f0ff"
  };

  // 4. Define the Light Mode color palette (Alexandria — High-End Editorial)
  const lightColors = {
    primary: "#094cb2",
    "primary-container": "#d6e3fc",
    secondary: "#44474f",
    "secondary-container": "#e1e2ec",
    "on-secondary": "#fafafa",
    tertiary: "#6d5e00",
    "tertiary-container": "#fcf2b8",
    background: "#fdfbf7",
    surface: "#fdfbf7",
    "surface-container-lowest": "#ffffff",
    "surface-container-low": "#f9f6ef",
    "surface-container": "#f4efe6",
    "surface-container-high": "#eee8dc",
    "surface-container-highest": "#e8e1d3",
    "surface-dim": "#ded6c5",
    "surface-bright": "#c7c7c7",
    outline: "#737781",
    "outline-variant": "#c3c6cf",
    "on-surface": "#1a1c22",
    "on-surface-variant": "#44474f",
    "on-primary": "#ffffff",
    "on-primary-container": "#001b3d",
    "on-tertiary": "#ffffff",
    "on-tertiary-container": "#221b00",
    error: "#ba1a1a",
    "error-container": "#ffdad6",
    "on-error": "#ffffff",
    "on-error-container": "#410002"
  };

  // 5. Initialize global tailwind configuration object
  window.tailwind = window.tailwind || {};
  window.tailwind.config = {
    darkMode: "class",
    theme: {
      extend: {
        // Automatically switch color dictionary based on active state
        colors: savedTheme === "dark" ? darkColors : lightColors,
        
        borderRadius: {
          DEFAULT: "0.125rem",
          lg: "0.25rem",
          xl: "0.5rem",
          full: "0.75rem"
        },
        
        spacing: {
          "margin-desktop": "2rem",
          "space-lg": "1.5rem",
          margin: "1rem",
          "space-sm": "0.5rem",
          "gutter-desktop": "1.5rem",
          "space-xs": "0.25rem",
          "space-xl": "2.5rem",
          gutter: "1rem",
          "space-md": "1rem"
        },
        
        fontFamily: {
          "telemetry-sm": ["JetBrains Mono"],
          "label-caps": ["JetBrains Mono"],
          "headline-lg": ["Space Grotesk"],
          "display-lg": ["Space Grotesk"],
          "headline-sm": ["Space Grotesk"],
          "body-md": ["Inter"],
          "telemetry-md": ["JetBrains Mono"],
          "body-lg": ["Inter"],
          "headline-md": ["Space Grotesk"],
          "display-lg-mobile": ["Space Grotesk"],
          "telemetry-lg": ["JetBrains Mono"],
          "body-sm": ["Inter"]
        },
        
        fontSize: {
          "telemetry-sm": ["12px", { lineHeight: "16px", fontWeight: "400" }],
          "label-caps": ["11px", { lineHeight: "14px", letterSpacing: "0.08em", fontWeight: "600" }],
          "headline-lg": ["24px", { lineHeight: "32px", letterSpacing: "-0.01em", fontWeight: "600" }],
          "display-lg": ["40px", { lineHeight: "48px", letterSpacing: "-0.02em", fontWeight: "700" }],
          "headline-sm": ["16px", { lineHeight: "24px", fontWeight: "600" }],
          "body-md": ["14px", { lineHeight: "20px", fontWeight: "400" }],
          "telemetry-md": ["16px", { lineHeight: "20px", letterSpacing: "-0.02em", fontWeight: "500" }],
          "body-lg": ["16px", { lineHeight: "24px", fontWeight: "400" }],
          "headline-md": ["20px", { lineHeight: "28px", fontWeight: "600" }],
          "display-lg-mobile": ["28px", { lineHeight: "36px", letterSpacing: "-0.01em", fontWeight: "700" }],
          "telemetry-lg": ["28px", { lineHeight: "32px", letterSpacing: "-0.03em", fontWeight: "500" }],
          "body-sm": ["12px", { lineHeight: "16px", fontWeight: "400" }]
        }
      }
    }
  };
})();

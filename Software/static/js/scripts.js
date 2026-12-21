
document.addEventListener("DOMContentLoaded", () => {
  // --- 1. Mobile Menu Toggle ---
  const mobileBtn = document.getElementById("mobile-menu-btn");
  const mobileMenu = document.getElementById("mobile-menu");
  const menuIcon = document.getElementById("mobile-menu-icon");

  if (mobileBtn && mobileMenu) {
    mobileBtn.addEventListener("click", () => {
      mobileMenu.classList.toggle("hidden");
      mobileMenu.classList.toggle("flex");

      if (mobileMenu.classList.contains("hidden")) {
        menuIcon.textContent = "menu";
      } else {
        menuIcon.textContent = "close";
      }
    });
  }

  // --- 2. Profile Dropdown Toggle ---
  const profileBtn = document.getElementById("profile-menu-btn");
  const profileDropdown = document.getElementById("profile-dropdown");

  if (profileBtn && profileDropdown) {
    profileBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      profileDropdown.classList.toggle("hidden");
    });

    document.addEventListener("click", (e) => {
      if (!profileDropdown.contains(e.target) && !profileBtn.contains(e.target)) {
        profileDropdown.classList.add("hidden");
      }
    });
  }

  // --- 3. Theme Toggle Switcher ---
  const themeToggleBtn = document.getElementById("theme-toggle-btn");
  const themeToggleIcon = document.getElementById("theme-toggle-icon");
  const themeToggleText = document.getElementById("theme-toggle-text");

  const currentTheme = localStorage.getItem("theme") || "dark";

  if (themeToggleIcon && themeToggleText) {
    if (currentTheme === "dark") {
      themeToggleIcon.textContent = "light_mode";
      themeToggleText.textContent = "Switch to Light Mode";
    } else {
      themeToggleIcon.textContent = "dark_mode";
      themeToggleText.textContent = "Switch to Dark Mode";
    }
  }

  if (themeToggleBtn) {
    themeToggleBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();

      const newTheme = currentTheme === "dark" ? "light" : "dark";
      localStorage.setItem("theme", newTheme);
      window.location.reload();
    });
  }
});

// --- 4. Live ESP32 & MQTT Connection Status Poller ---
const esp32Dot = document.getElementById("esp32-status-dot");
const esp32Text = document.getElementById("esp32-status-text");
const esp32WifiIcon = document.getElementById("esp32-wifi-icon");
const esp32WifiText = document.getElementById("esp32-wifi-text");
const esp32Badge = document.getElementById("esp32-status-badge");

const mqttPing = document.getElementById("mqtt-status-ping");
const mqttDot = document.getElementById("mqtt-status-dot");
const mqttText = document.getElementById("mqtt-status-text");

function renderNodeStatus(data) {
  const espOnline = Boolean(data.esp32_online);
  const mqttUp = Boolean(data.mqtt_connected);

  if (esp32Dot && esp32Text) {
    if (espOnline) {
      esp32Dot.className = "w-1.5 h-1.5 rounded-full bg-tertiary animate-pulse shadow-[0_0_8px_currentColor]";
      esp32Text.className = "font-label-caps text-label-caps text-tertiary";
      esp32Text.textContent = "ONLINE";
      if (esp32WifiIcon) {
        esp32WifiIcon.textContent = "wifi";
        esp32WifiIcon.className = "material-symbols-outlined text-tertiary text-[14px]";
      }
      if (esp32WifiText) {
        esp32WifiText.className = "font-label-caps text-label-caps text-tertiary";
      }
    } else {
      esp32Dot.className = "w-1.5 h-1.5 rounded-full bg-error";
      esp32Text.className = "font-label-caps text-label-caps text-error";
      esp32Text.textContent = "OFFLINE";
      if (esp32WifiIcon) {
        esp32WifiIcon.textContent = "wifi_off";
        esp32WifiIcon.className = "material-symbols-outlined text-error text-[14px]";
      }
      if (esp32WifiText) {
        esp32WifiText.className = "font-label-caps text-label-caps text-error";
      }
    }

    if (esp32Badge) {
      esp32Badge.title = data.last_seen
        ? `Last telemetry: ${new Date(data.last_seen).toLocaleTimeString()}`
        : "No telemetry received yet";
    }
  }

  if (mqttPing && mqttDot && mqttText) {
    if (mqttUp) {
      mqttPing.className = "w-2.5 h-2.5 rounded-full bg-tertiary animate-ping absolute";
      mqttDot.className = "w-2.5 h-2.5 rounded-full bg-tertiary relative shadow-[0_0_8px_currentColor]";
      mqttText.className = "font-telemetry-sm text-[11px] text-tertiary font-bold tracking-wider leading-tight";
      mqttText.textContent = "CONNECTED";
    } else {
      mqttPing.className = "w-2.5 h-2.5 rounded-full bg-error absolute opacity-0";
      mqttDot.className = "w-2.5 h-2.5 rounded-full bg-error relative";
      mqttText.className = "font-telemetry-sm text-[11px] text-error font-bold tracking-wider leading-tight";
      mqttText.textContent = "DISCONNECTED";
    }
  }
}

if (esp32Text || mqttText) {
  const pollSystemStatus = () => {
    fetch("/api/status")
      .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
      .then(renderNodeStatus)
      .catch(() => renderNodeStatus({ mqtt_connected: false, esp32_online: false }));
  };

  pollSystemStatus();
  setInterval(pollSystemStatus, 3000);
}
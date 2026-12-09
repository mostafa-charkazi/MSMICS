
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
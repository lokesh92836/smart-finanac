(function () {
  "use strict";

  const root = document.documentElement;
  const themeToggleBtn = document.getElementById("themeToggleBtn");
  const themeIcon = document.getElementById("themeToggleIcon");

  function applyTheme(theme) {
    const valid = theme === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", valid);
    root.setAttribute("data-bs-theme", valid);
    localStorage.setItem("set_theme", valid);
    if (themeIcon) {
      themeIcon.className = valid === "dark" ? "fa-solid fa-sun" : "fa-solid fa-moon";
    }
    window.dispatchEvent(new CustomEvent("themeChanged", { detail: { theme: valid } }));
  }

  // Initialize theme from localStorage or server preference
  const savedTheme = localStorage.getItem("set_theme") || root.getAttribute("data-theme") || "light";
  applyTheme(savedTheme);

  if (themeToggleBtn) {
    themeToggleBtn.addEventListener("click", function () {
      const current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);

      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content");
      const endpoint = themeToggleBtn.dataset.endpoint;
      if (endpoint && csrfToken) {
        fetch(endpoint, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ theme: next }),
        }).catch(() => {});
      }
    });
  }

  // Mobile sidebar toggle
  const sidebar = document.getElementById("appSidebar");
  const sidebarToggle = document.getElementById("sidebarToggleBtn");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");

  function closeSidebar() {
    sidebar?.classList.remove("open");
    sidebarBackdrop?.classList.remove("show");
  }

  if (sidebarToggle && sidebar) {
    sidebarToggle.addEventListener("click", function () {
      sidebar.classList.toggle("open");
      sidebarBackdrop?.classList.toggle("show");
    });
  }
  sidebarBackdrop?.addEventListener("click", closeSidebar);

  // Auto-dismiss flash alerts after 6 seconds
  setTimeout(function () {
    document.querySelectorAll(".alert-dismissible.auto-fade").forEach(function (el) {
      if (window.bootstrap && window.bootstrap.Alert) {
        const alertInst = window.bootstrap.Alert.getOrCreateInstance(el);
        alertInst.close();
      }
    });
  }, 6000);
})();

// Global Chart.js theme helper
window.FinanceCharts = {
  getColors: function () {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      text: isDark ? "#cbd5e1" : "#475569",
      grid: isDark ? "rgba(148, 163, 184, 0.14)" : "rgba(15, 23, 42, 0.08)",
      navy: "#1e3a8a",
      blue: "#3b82f6",
      emerald: "#10b981",
      danger: "#ef4444",
      warning: "#f59e0b",
    };
  },
};

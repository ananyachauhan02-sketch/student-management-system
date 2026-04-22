(() => {
  const key = "brightsite-theme";
  const toggle = document.getElementById("theme-toggle");
  const menuToggle = document.getElementById("menu-toggle");
  const nav = document.getElementById("site-nav");

  if (!toggle) {
    return;
  }

  const applyTheme = (theme) => {
    document.documentElement.setAttribute("data-theme", theme);
    toggle.textContent = theme === "light" ? "🌞" : "🌙";
  };

  const savedTheme = localStorage.getItem(key) || "dark";
  applyTheme(savedTheme);

  toggle.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    const next = current === "dark" ? "light" : "dark";
    localStorage.setItem(key, next);
    applyTheme(next);
  });

  if (menuToggle && nav) {
    menuToggle.addEventListener("click", () => {
      nav.classList.toggle("open");
      const isOpen = nav.classList.contains("open");
      menuToggle.setAttribute("aria-expanded", String(isOpen));
      menuToggle.textContent = isOpen ? "✕" : "☰";
    });
  }
})();

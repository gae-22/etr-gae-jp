(function () {
    const root = document.documentElement;
    const meta = document.getElementById("themeColorMeta");
    const setMeta = (mode) => {
        const color = mode === "dark" ? "#0f172a" : "#ffffff";
        if (meta) meta.setAttribute("content", color);
    };
    const stored = localStorage.getItem("theme");
    if (stored === "light" || stored === "dark") {
        root.setAttribute("data-theme", stored);
        setMeta(stored);
    } else {
        const prefersDark =
            window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
        const mode = prefersDark ? "dark" : "light";
        root.setAttribute("data-theme", mode);
        setMeta(mode);
    }
    const btn = document.getElementById("themeToggle");
    if (btn) {
        btn.addEventListener("click", () => {
            const current = root.getAttribute("data-theme");
            const next = current === "light" ? "dark" : "light";
            root.setAttribute("data-theme", next);
            localStorage.setItem("theme", next);
            setMeta(next);
        });
    }
    // Set current year in footer
    const y = document.getElementById("yearSpan");
    if (y) y.textContent = String(new Date().getFullYear());
})();

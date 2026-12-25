(() => {
    const key = "neon-ssg-appearance";
    const valid = ["system", "light", "dark"];
    let preference = "system";
    try {
        const saved = localStorage.getItem(key);
        if (valid.includes(saved)) preference = saved;
    } catch {
        // Storage may be unavailable in private or restricted contexts.
    }

    function apply() {
        if (preference === "system") {
            delete document.documentElement.dataset.theme;
        } else {
            document.documentElement.dataset.theme = preference;
        }
    }

    apply();
    function initialise() {
        const control = document.getElementById("neon-appearance");
        control.value = preference;
        control.addEventListener("change", () => {
            preference = control.value;
            apply();
            try {
                localStorage.setItem(key, preference);
            } catch {
                // Keep the current choice for this page.
            }
        });
        control.parentElement.hidden = false;
        if (window.matchMedia("(max-width: 48rem)").matches) {
            document.querySelector(".nav-menu").open = false;
        }
    }

    document.addEventListener("DOMContentLoaded", initialise);
    document.addEventListener("neon:page", initialise);
})();

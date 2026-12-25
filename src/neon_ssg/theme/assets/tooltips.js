(() => {
    let listeners;
    function initialise() {
        listeners?.abort();
        listeners = new AbortController();
        const {signal} = listeners;
        let nextId = 0;
        let active = null;
        let hideTimer;

        function hide() {
            clearTimeout(hideTimer);
            if (active) active.hidden = true;
            active = null;
        }

        function show(element, tooltip) {
            hide();
            active = tooltip;
            tooltip.hidden = false;
            const bounds = element.getBoundingClientRect();
            const size = tooltip.getBoundingClientRect();
            const left = Math.max(8, Math.min(bounds.left, window.innerWidth - size.width - 8));
            const top = bounds.bottom + size.height + 8 < window.innerHeight
                ? bounds.bottom + 4 : Math.max(8, bounds.top - size.height - 4);
            tooltip.style.left = `${left}px`;
            tooltip.style.top = `${top}px`;
        }

        for (const element of document.querySelectorAll("main [title]")) {
            const text = element.getAttribute("title");
            if (!text) continue;
            const tooltip = document.createElement("div");
            tooltip.className = "content-tooltip";
            tooltip.setAttribute("role", "tooltip");
            do {
                tooltip.id = `neon-tooltip-${++nextId}`;
            } while (document.getElementById(tooltip.id));
            tooltip.textContent = text;
            tooltip.hidden = true;
            document.body.append(tooltip);
            const description = element.getAttribute("aria-describedby");
            element.setAttribute("aria-describedby", [description, tooltip.id].filter(Boolean).join(" "));
            element.removeAttribute("title");
            if (element.tabIndex < 0) element.tabIndex = 0;
            element.classList.add("tooltip-trigger");

            function leave() {
                if (active === tooltip && document.activeElement !== element) {
                    hideTimer = setTimeout(hide, 150);
                }
            }
            element.addEventListener("pointerenter", () => show(element, tooltip));
            element.addEventListener("pointerleave", leave);
            element.addEventListener("focus", () => show(element, tooltip));
            element.addEventListener("blur", () => {
                if (active === tooltip) hide();
            });
            tooltip.addEventListener("pointerenter", () => clearTimeout(hideTimer));
            tooltip.addEventListener("pointerleave", leave);
        }
        document.addEventListener("keydown", event => {
            if (event.key === "Escape") hide();
        }, {signal});
        window.addEventListener("scroll", hide, {passive: true, signal});
        window.addEventListener("resize", hide, {signal});
    }
    initialise();
    document.addEventListener("neon:page", initialise);
})();

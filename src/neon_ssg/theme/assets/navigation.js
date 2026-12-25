(() => {
    let listeners;
    function initialise() {
        listeners?.abort();
        listeners = new AbortController();
        const {signal} = listeners;
        const top = document.querySelector(".back-to-top");
        const follow = document.querySelector(".toc-follow");
        const tracking = document.body.hasAttribute("data-nav-tracking");
        const links = [...document.querySelectorAll(".page-toc a[href^='#']")];
        const headings = links.map(link => {
            try {
                return {link, heading: document.getElementById(decodeURIComponent(link.hash.slice(1)))};
            } catch {
                return {link, heading: null};
            }
        }).filter(item => item.heading);
        let current = null;
        let scheduled = false;

        if (top) {
            top.classList.add("floating");
            top.hidden = window.scrollY < 300;
        }

        function update(trackURL) {
            if (top) top.hidden = window.scrollY < 300;
            if (!tracking && !follow) return;
            let active = null;
            for (const item of headings) {
                if (item.heading.getBoundingClientRect().top <= 96) active = item;
                else break;
            }
            if (active === current) return;
            if (current && follow) current.link.removeAttribute("aria-current");
            current = active;
            if (active && follow) {
                active.link.setAttribute("aria-current", "location");
                const bounds = follow.getBoundingClientRect();
                const linkBounds = active.link.getBoundingClientRect();
                if (linkBounds.top < bounds.top) follow.scrollTop -= bounds.top - linkBounds.top;
                else if (linkBounds.bottom > bounds.bottom) follow.scrollTop += linkBounds.bottom - bounds.bottom;
            }
            if (tracking && trackURL) {
                const url = new URL(window.location.href);
                url.hash = active ? active.link.hash : "";
                if (url.href !== window.location.href) history.replaceState(history.state, "", url);
            }
        }

        update(false);
        window.addEventListener("scroll", () => {
            if (scheduled) return;
            scheduled = true;
            requestAnimationFrame(() => {
                if (signal.aborted) return;
                scheduled = false;
                update(true);
            });
        }, {passive: true, signal});
        window.addEventListener("hashchange", () => update(false), {signal});
    }
    initialise();
    document.addEventListener("neon:page", initialise);
})();

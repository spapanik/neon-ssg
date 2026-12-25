(() => {
    const root = new URL(document.body.dataset.neonRoot, document.baseURI);
    const scripts = [...document.querySelectorAll("script[data-neon]")].map(script => script.src);
    const metadata = [
        "meta[name=description]", "meta[name=author]", "link[rel=canonical]",
        "link[rel=alternate]", "link[rel=icon]", "style"
    ].join(",");
    let progress = document.querySelector(".page-progress");
    let active;
    let page = location.pathname + location.search;
    history.scrollRestoration = "manual";

    function rememberPosition() {
        if (page !== location.pathname + location.search) return;
        history.replaceState({...history.state, scroll: [scrollX, scrollY]}, "");
    }

    function cancel() {
        active?.abort();
        active = undefined;
        if (progress) progress.hidden = true;
        document.body.removeAttribute("aria-busy");
    }

    function showPage(next, url, restoring) {
        if (!restoring) {
            rememberPosition();
            history.pushState(null, "", url);
        }
        page = location.pathname + location.search;
        document.title = next.title;
        document.documentElement.lang = next.documentElement.lang;
        document.documentElement.dir = next.documentElement.dir;
        for (const element of document.head.querySelectorAll(metadata)) element.remove();
        document.head.append(...next.head.querySelectorAll(metadata));
        document.body.replaceWith(next.body);
        progress = document.querySelector(".page-progress");
        document.dispatchEvent(new Event("neon:page"));

        let target;
        try {
            target = document.getElementById(decodeURIComponent(url.hash.slice(1)));
        } catch {
            // Invalid percent escapes have no matching fragment.
        }
        const focus = target || document.querySelector("main");
        if (focus.tabIndex < 0) focus.tabIndex = -1;
        focus.focus({preventScroll: true});
        if (restoring && history.state?.scroll) {
            window.scrollTo(...history.state.scroll);
        } else if (target) {
            target.scrollIntoView();
        } else {
            window.scrollTo(0, 0);
        }
    }

    async function visit(url, restoring) {
        cancel();
        const request = new AbortController();
        active = request;
        if (progress) progress.hidden = false;
        document.body.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(url, {signal: request.signal});
            if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) {
                throw new Error("Page unavailable");
            }
            const html = await response.text();
            if (request !== active) return;
            const destination = new URL(response.url);
            destination.hash = url.hash;
            if (destination.origin !== root.origin || !destination.pathname.startsWith(root.pathname)) {
                throw new Error("Outside site");
            }
            const next = new DOMParser().parseFromString(html, "text/html");
            const nextScripts = [...next.querySelectorAll("script[data-neon]")];
            // Pages with custom scripts or a different theme require a normal
            // document load, including the browser's script execution order.
            if (!next.body.dataset.neonRoot || !next.querySelector("main") ||
                next.querySelector("script:not([data-neon], [data-neon-preview])") ||
                nextScripts.length !== scripts.length ||
                nextScripts.some((script, i) =>
                    new URL(script.getAttribute("src"), destination).href !== scripts[i])) {
                throw new Error("Full page load required");
            }
            showPage(next, destination, restoring);
        } catch {
            if (request !== active) return;
            if (restoring) location.reload();
            else location.assign(url);
        } finally {
            if (request === active) cancel();
        }
    }

    document.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey ||
            event.metaKey || event.shiftKey || event.altKey) return;
        const link = event.target.closest("a[href]");
        if (!link || link.hasAttribute("download") || link.target ||
            link.relList.contains("external")) return;
        const url = new URL(link.href);
        if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname) ||
            !/\/(?:[^/]*\.html)?$/i.test(url.pathname)) return;
        if (url.pathname === location.pathname && url.search === location.search) {
            cancel();
            return;
        }
        event.preventDefault();
        visit(url, false);
    });
    window.addEventListener("popstate", () => {
        if (location.pathname + location.search !== page) {
            visit(new URL(location.href), true);
        } else {
            cancel();
            if (history.state?.scroll) window.scrollTo(...history.state.scroll);
        }
    });
    window.addEventListener("scroll", rememberPosition, {passive: true});
    window.addEventListener("pagehide", cancel);
})();

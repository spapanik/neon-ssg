(() => {
    const panel = document.querySelector(".site-search");
    const input = panel.querySelector("input");
    const results = panel.querySelector(".search-results");
    const status = results.querySelector("p");
    const list = results.querySelector("ul");
    const indexURL = new URL(panel.dataset.index, document.baseURI);
    const language = document.documentElement.lang;
    const normalise = text => text.normalize("NFC").toLocaleLowerCase(language);
    let index;
    let generation = 0;
    panel.hidden = false;

    input.addEventListener("input", async () => {
        const current = ++generation;
        const query = normalise(input.value.trim());
        results.hidden = !query;
        list.replaceChildren();
        if (!query) return;
        status.textContent = panel.dataset.searching;
        try {
            index ??= fetch(indexURL).then(response => {
                if (!response.ok) throw new Error("Search index unavailable");
                return response.json();
            });
            const pages = await index;
            if (current !== generation) return;
            const terms = query.split(/\s+/);
            const matches = pages.filter(page => terms.every(term =>
                normalise(page.title + " " + page.text).includes(term)
            ));
            matches.sort((a, b) => Number(normalise(b.title).includes(query)) -
                Number(normalise(a.title).includes(query)));
            status.textContent = matches.length ? `${panel.dataset.results} (${matches.length})` : panel.dataset.empty;
            for (const page of matches.slice(0, 30)) {
                const item = document.createElement("li");
                const link = document.createElement("a");
                link.href = new URL("../" + page.url, indexURL);
                link.textContent = page.title;
                item.append(link);
                list.append(item);
            }
        } catch {
            index = undefined;
            if (current === generation) status.textContent = panel.dataset.unavailable;
        }
    });
    panel.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            results.hidden = true;
            input.focus();
        }
    });
})();

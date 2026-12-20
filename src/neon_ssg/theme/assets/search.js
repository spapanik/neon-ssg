(() => {
    const panel = document.querySelector(".site-search");
    const input = panel.querySelector("input");
    const results = panel.querySelector(".search-results");
    const status = results.querySelector("p");
    const list = results.querySelector("ul");
    const indexURL = new URL(panel.dataset.index, document.baseURI);
    let index;
    panel.hidden = false;

    input.addEventListener("input", async () => {
        const query = input.value.trim().toLocaleLowerCase();
        results.hidden = !query;
        list.replaceChildren();
        if (!query) return;
        status.textContent = "Searching…";
        try {
            index ??= fetch(indexURL).then(response => {
                if (!response.ok) throw new Error("Search index unavailable");
                return response.json();
            });
            const pages = await index;
            if (input.value.trim().toLocaleLowerCase() !== query) return;
            const terms = query.split(/\s+/);
            const matches = pages.filter(page => terms.every(term =>
                (page.title + " " + page.text).toLocaleLowerCase().includes(term)
            ));
            matches.sort((a, b) => Number(b.title.toLocaleLowerCase().includes(query)) -
                Number(a.title.toLocaleLowerCase().includes(query)));
            status.textContent = matches.length ? `${matches.length} results` : "No matching pages.";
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
            status.textContent = "Search unavailable. Try again.";
        }
    });
    panel.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            results.hidden = true;
            input.focus();
        }
    });
})();

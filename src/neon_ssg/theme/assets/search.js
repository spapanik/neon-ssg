(() => {
    function initialise() {
        const panel = document.querySelector(".site-search");
        const input = panel.querySelector("input[type=search]");
        const results = panel.querySelector(".search-results");
        const status = results.querySelector("p[role=status]");
        const list = results.querySelector(".search-matches");
        const suggestions = panel.querySelector(".search-suggestions");
        const share = panel.querySelector(".search-share");
        const link = panel.querySelector(".search-link");
        const feedback = panel.querySelector(".share-feedback");
        const indexURL = new URL(panel.dataset.index, document.baseURI);
        const language = document.documentElement.lang;
        const normalise = text => text.normalize("NFC").toLocaleLowerCase(language);
        let index;
        let generation = 0;
        panel.hidden = false;

        function suggest(matches, query) {
            const titles = new Set();
            for (const page of matches) {
                const title = normalise(page.title);
                if (title === query || !title.includes(query) || titles.has(title)) continue;
                titles.add(title);
                const item = document.createElement("li");
                const choice = document.createElement("button");
                choice.type = "button";
                choice.textContent = page.title;
                choice.addEventListener("click", () => {
                    input.value = page.title;
                    input.focus();
                    search();
                });
                item.append(choice);
                suggestions.querySelector("ul").append(item);
                if (titles.size === 5) break;
            }
            suggestions.hidden = !titles.size;
        }

        async function search() {
            const current = ++generation;
            const query = normalise(input.value.trim());
            results.hidden = !query;
            list.replaceChildren();
            status.textContent = "";
            if (suggestions) {
                suggestions.hidden = true;
                suggestions.querySelector("ul").replaceChildren();
            }
            if (share) {
                link.hidden = true;
                feedback.textContent = "";
                const url = new URL(location.href);
                if (query) url.searchParams.set("q", input.value.trim());
                else url.searchParams.delete("q");
                link.value = url.href;
                if (new URL(location.href).searchParams.has("q")) {
                    history.replaceState(history.state, "", url);
                }
            }
            if (!query) return;
            status.textContent = panel.dataset.searching;
            try {
                index ??= fetch(indexURL)
                    .then(response => {
                        if (!response.ok) throw new Error("Search index unavailable");
                        return response.json();
                    })
                    .catch(error => {
                        index = undefined;
                        throw error;
                    });
                const pages = await index;
                if (current !== generation || !panel.isConnected) return;
                const terms = query.split(/\s+/);
                const matches = pages.filter(page => terms.every(term =>
                    normalise(page.title + " " + page.text).includes(term)
                ));
                matches.sort((a, b) => Number(normalise(b.title).includes(query)) -
                    Number(normalise(a.title).includes(query)));
                if (suggestions) suggest(matches, query);
                status.textContent = matches.length
                    ? `${panel.dataset.results} (${matches.length})` : panel.dataset.empty;
                for (const page of matches.slice(0, 30)) {
                    const item = document.createElement("li");
                    const anchor = document.createElement("a");
                    anchor.href = new URL("../" + page.url, indexURL);
                    anchor.textContent = page.title;
                    item.append(anchor);
                    list.append(item);
                }
            } catch {
                if (current !== generation || !panel.isConnected) return;
                status.textContent = panel.dataset.unavailable;
            }
        }

        if (share) {
            share.addEventListener("click", async () => {
                const current = generation;
                try {
                    await navigator.clipboard.writeText(link.value);
                    if (current === generation) feedback.textContent = share.dataset.copied;
                } catch {
                    if (current !== generation || !panel.isConnected) return;
                    link.hidden = false;
                    link.focus();
                    link.select();
                }
            });
            input.value = new URL(location.href).searchParams.get("q") || "";
            if (input.value) search();
        }
        input.addEventListener("input", search);
        panel.addEventListener("keydown", event => {
            if (event.key === "Escape") {
                results.hidden = true;
                input.focus();
            } else if (suggestions && !suggestions.hidden &&
                       ["ArrowDown", "ArrowUp"].includes(event.key)) {
                const choices = [input, ...suggestions.querySelectorAll("button")];
                const position = choices.indexOf(event.target);
                if (position === -1) return;
                const step = event.key === "ArrowDown" ? 1 : -1;
                event.preventDefault();
                choices[(position + step + choices.length) % choices.length].focus();
            }
        });
    }
    initialise();
    document.addEventListener("neon:page", initialise);
})();

// Run with Playwright Core on NODE_PATH and NEON_BROWSER set to a Chromium executable.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");

const executablePath = process.env.NEON_BROWSER;
const options = { skip: !executablePath, timeout: 20000 };
let browser, server, origin;

test.before(async () => {
    if (!executablePath) return;
    const { chromium } = require("playwright-core");
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "neon-theme-"));
    const write = (name, text) => {
        const file = path.join(root, name);
        fs.mkdirSync(path.dirname(file), {recursive: true});
        fs.writeFileSync(file, text);
    };
    write(".neon/ssg.yaml", `site: {name: Manual, url: 'https://example.org/manual/'}
theme:
  features: [nav.instant_progress, nav.back_to_top, toc.follow, code.copy,
             code.annotate, search.suggest, search.share, content.tooltips]
translations:
  default: [{name: English, lang: en, link: en}]
  alternate: [{name: Français, lang: fr, link: fr}]
`);
    for (const [lang, heading] of [["en", "Guide"], ["fr", "Café & thé"]]) {
        write(`docs/${lang}/index.md`, "# Home\n\n[Guide](guide.md?mode=1#details)\n\n[Other](other.md)");
        write(`docs/${lang}/guide.md`, `# ${heading}

## Details

~~~python
print(42)  # (1)!
~~~

1. **Explanation** with a [link](index.md).

[Help](index.md "Help")
`);
        write(`docs/${lang}/other.md`, "# Other");
    }
    execFileSync("ssg", ["build", "--strict"], {cwd: root});
    const site = path.join(root, "site");
    server = http.createServer((request, response) => {
        const url = new URL(request.url, origin);
        const relative = url.pathname.slice("/manual/".length);
        const file = path.join(site, relative, relative.endsWith("/") ? "index.html" : "");
        if (!url.pathname.startsWith("/manual/") || !file.startsWith(site + path.sep) ||
            !fs.existsSync(file)) {
            response.writeHead(404).end();
            return;
        }
        const types = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
            ".json": "application/json", ".svg": "image/svg+xml"};
        response.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
        fs.createReadStream(file).pipe(response);
    });
    await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
    origin = `http://127.0.0.1:${server.address().port}`;
    browser = await chromium.launch({executablePath, headless: true});
    server.on("close", () => fs.rmSync(root, {recursive: true, force: true}));
});

test.after(async () => {
    await browser?.close();
    server?.close();
});

async function open(t, route = "en/", settings = {}) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(4000);
    t.after(() => page.close());
    await page.goto(`${origin}/manual/${route}`);
    return page;
}

test("instant navigation restores history and initialises each page", options, async t => {
    const page = await open(t);
    await page.locator("#neon-appearance").selectOption("dark");
    await page.evaluate(() => { window.retained = true; });
    await page.locator("main a").first().click();
    await page.waitForURL("**/guide/?mode=1#details");
    assert.equal(await page.evaluate(() => document.activeElement.id), "details");
    assert.equal(await page.title(), "Guide · Manual");
    assert.equal(await page.locator("link[rel=canonical]").getAttribute("href"),
        "https://example.org/manual/en/guide/");
    assert.equal(await page.locator(".code-copy").count(), 1);
    assert.equal(await page.locator("a.tooltip-trigger").count(), 1);
    await page.locator('.languages a[lang="fr"]').click();
    await page.waitForURL("**/fr/guide/");
    assert.equal(await page.locator("html").getAttribute("lang"), "fr");
    assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
    assert.equal(await page.locator(".code-copy").getAttribute("aria-label"), "Copier le code");
    assert.equal(await page.locator(".page-progress").count(), 1);
    await page.goBack();
    await page.locator('html[lang="en"] .code-copy').waitFor();
    assert.equal(await page.title(), "Guide · Manual");
    await page.goBack();
    await page.locator("main h1").filter({hasText: "Home"}).waitFor();
    await page.goForward();
    await page.locator(".code-copy").waitFor();
    assert.equal(await page.evaluate(() => window.retained), true);
    assert.equal(await page.locator(".page-progress").isVisible(), false);
});

test("a later navigation wins and failed fetches fall back to the browser", options, async t => {
    const page = await open(t);
    let release;
    const pending = new Promise(resolve => { release = resolve; });
    await page.route("**/guide/**", async route => {
        await pending;
        await route.continue().catch(() => {});
    });
    await page.locator("main a").first().click();
    await page.locator(".page-progress").waitFor();
    await page.getByRole("link", {name: "Other", exact: true}).last().click();
    await page.waitForURL("**/other/");
    release();
    assert.equal(await page.title(), "Other · Manual");
    assert.equal(await page.locator(".page-progress").isVisible(), false);
    await page.route("**/en/", route => route.request().resourceType() === "fetch"
        ? route.abort() : route.continue());
    await page.locator('.site-nav a[href="../"]').click();
    await page.waitForURL("**/en/");
    assert.equal(await page.title(), "Home · Manual");
});

test("keyboard and touch annotations leave the copied code clean", options, async t => {
    const page = await open(t, "en/guide/", {hasTouch: true});
    await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
    const marker = page.locator(".code-annotation");
    await marker.focus();
    await page.keyboard.press("Enter");
    await page.locator(".code-annotations li:target").waitFor();
    await marker.tap();
    await page.locator(".code-copy").tap();
    await page.locator(".copy-feedback").filter({hasText: "Copied"}).waitFor();
    assert.equal((await page.evaluate(() => navigator.clipboard.readText())).trim(), "print(42)");
});

test("suggestions and shared URLs follow the locale and preserve the subpath", options, async t => {
    const page = await open(t, "fr/?mode=1#home");
    const input = page.locator("#neon-search");
    await input.fill("CAFE\u0301");
    await page.locator(".search-suggestions button").waitFor();
    await input.press("ArrowDown");
    await page.keyboard.press("Enter");
    assert.equal(await input.inputValue(), "Café & thé");
    await page.evaluate(() => Object.defineProperty(navigator, "clipboard", {value: undefined}));
    await page.locator(".search-share").click();
    const url = new URL(await page.locator(".search-link").inputValue());
    assert.equal(url.pathname, "/manual/fr/");
    assert.equal(url.searchParams.get("mode"), "1");
    assert.equal(url.searchParams.get("q"), "Café & thé");
    assert.equal(url.hash, "#home");
    await page.goto(url.href);
    await page.locator(".search-matches a").waitFor();
    assert.equal(await input.inputValue(), "Café & thé");
    assert.equal(await page.locator(".search-matches a").innerText(), "Café & thé");
    await input.fill("");
    assert.equal(await page.locator(".search-results").isVisible(), false);
    assert.equal(new URL(page.url()).searchParams.has("q"), false);
});

test("search ignores stale queries, handles empty indexes and retries errors", options, async t => {
    const page = await open(t);
    let attempts = 0;
    await page.route("**/search.json", route => {
        attempts++;
        return attempts === 1 ? route.abort() : route.fulfill({json: []});
    });
    const input = page.locator("#neon-search");
    await input.fill("guide");
    await page.getByText("Search unavailable. Try again.").waitFor();
    await input.fill("old");
    await input.fill("new");
    await page.getByText("No matching pages.").waitFor();
    assert.equal(attempts, 2);
    assert.equal(await page.locator(".search-suggestions").isVisible(), false);
    await input.press("Escape");
    assert.equal(await page.locator(".search-results").isVisible(), false);
});

test("without JavaScript the links and explanations remain usable", options, async t => {
    const page = await open(t, "en/", {javaScriptEnabled: false});
    await page.locator("main a").first().click();
    await page.waitForURL("**/guide/?mode=1#details");
    await page.locator(".code-annotation").click();
    await page.locator(".code-annotations li:target").waitFor();
    assert.equal(await page.locator(".code-annotations strong").innerText(), "Explanation");
    assert.equal(await page.locator(".site-search").isVisible(), false);
});

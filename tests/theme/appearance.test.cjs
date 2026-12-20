const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const script = fs.readFileSync(
    path.join(__dirname, "../../src/neon_ssg/theme/assets/appearance.js"), "utf8"
);

function load(storage) {
    const dataset = {};
    const control = {
        parentElement: { hidden: true },
        addEventListener(event, listener) { this[event] = listener; },
    };
    let ready;
    vm.runInNewContext(script, {
        localStorage: storage,
        document: {
            documentElement: { dataset },
            addEventListener(event, listener) { ready = listener; },
            getElementById: () => control,
        },
    });
    return { dataset, control, ready };
}

test("system default, switching, and persisted choice on a second page", () => {
    let saved = null;
    const storage = {
        getItem: () => saved,
        setItem: (key, value) => { saved = value; },
    };
    const first = load(storage);
    assert.equal(first.dataset.theme, undefined);
    first.ready();
    assert.equal(first.control.value, "system");
    assert.equal(first.control.parentElement.hidden, false);
    first.control.value = "dark";
    first.control.change();
    assert.equal(first.dataset.theme, "dark");
    assert.equal(saved, "dark");

    const second = load(storage);
    assert.equal(second.dataset.theme, "dark");
    second.ready();
    assert.equal(second.control.value, "dark");
    second.control.value = "light";
    second.control.change();
    assert.equal(second.dataset.theme, "light");
    second.control.value = "system";
    second.control.change();
    assert.equal(second.dataset.theme, undefined);
    assert.equal(saved, "system");
});

test("unavailable storage and invalid saved values", () => {
    const unavailable = load({
        getItem() { throw new Error("denied"); },
        setItem() { throw new Error("denied"); },
    });
    unavailable.ready();
    assert.equal(unavailable.control.value, "system");
    unavailable.control.value = "light";
    unavailable.control.change();
    assert.equal(unavailable.dataset.theme, "light");
    assert.equal(load({ getItem: () => "unexpected" }).dataset.theme, undefined);
});

(() => {
    for (const block of document.querySelectorAll("main pre")) {
        const code = block.querySelector("code");
        if (!code) continue;
        const wrapper = document.createElement("div");
        wrapper.className = "code-block";
        const button = document.createElement("button");
        button.type = "button";
        button.className = "code-copy";
        button.textContent = "Copy code";
        const feedback = document.createElement("span");
        feedback.className = "copy-feedback";
        feedback.setAttribute("role", "status");
        block.before(wrapper);
        wrapper.append(button, feedback, block);
        button.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(code.textContent);
                feedback.textContent = "Copied";
            } catch {
                const range = document.createRange();
                range.selectNodeContents(code);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
                feedback.textContent = "Code selected. Use your copy shortcut.";
            }
        });
    }
})();

const tabs = document.querySelector(".lab-tabs");
const tabButtons = [...tabs.querySelectorAll("[role=tab]")];
tabs.hidden = false;

for (const tab of tabButtons) {
    document.getElementById(tab.getAttribute("aria-controls")).setAttribute("aria-labelledby", tab.id);
}

function showProject(nextTab) {
    for (const tab of tabButtons) {
        const active = tab === nextTab;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
    }
}

tabs.addEventListener("click", (event) => {
    const tab = event.target.closest("[role=tab]");
    if (tab) showProject(tab);
});

tabs.addEventListener("keydown", (event) => {
    const index = tabButtons.indexOf(event.target);
    if (index < 0) return;
    let nextIndex;
    switch (event.key) {
        case "ArrowLeft": nextIndex = (index - 1 + tabButtons.length) % tabButtons.length; break;
        case "ArrowRight": nextIndex = (index + 1) % tabButtons.length; break;
        case "Home": nextIndex = 0; break;
        case "End": nextIndex = tabButtons.length - 1; break;
        default: return;
    }
    event.preventDefault();
    showProject(tabButtons[nextIndex]);
    tabButtons[nextIndex].focus();
});

const demonstrations = {
    lucid: {
        missing: {
            "lucid-input": "Household size · unknown",
            "lucid-output": "Ask a follow-up",
            "lucid-detail": "“How many people live in your household?”",
        },
        known: {
            "lucid-input": "Household size · provided",
            "lucid-output": "Check the rules",
            "lucid-detail": "The engine has this input and can continue checking eligibility.",
        },
    },
    osiris: {
        plain: {
            "osiris-input": "One qwen3 plain-generation comparison",
            "osiris-before": "~100 s",
            "osiris-after": "~10 s",
            "osiris-detail": "Same answer in the benchmark, using Ollama’s native API.",
        },
        tool: {
            "osiris-input": "One scheduling-tool request",
            "osiris-before": "100–155 s",
            "osiris-after": "42.3 s",
            "osiris-detail": "Measured with the full tool registry on the same CPU-only setup.",
        },
    },
    mcp: {
        original: {
            "mcp-input": "Review queue · 40 flags",
            "mcp-detail": "16 accurate flags · 24 other flags",
        },
        updated: {
            "mcp-input": "Review queue · 22 flags",
            "mcp-detail": "16 accurate flags · 6 other flags",
        },
    },
};

for (const controls of document.querySelectorAll("[data-demo]")) {
    controls.hidden = false;
    controls.addEventListener("click", (event) => {
        const choice = event.target.closest("button");
        if (!choice || choice.getAttribute("aria-pressed") === "true") return;
        for (const button of controls.querySelectorAll("button")) {
            button.setAttribute("aria-pressed", String(button === choice));
        }

        const demo = controls.dataset.demo;
        const option = choice.dataset.option;
        for (const [id, text] of Object.entries(demonstrations[demo][option])) {
            document.getElementById(id).textContent = text;
        }

        if (demo === "mcp") {
            document.getElementById("mcp-other-bar").classList.toggle("is-filtered", option === "updated");
        }
    });
}

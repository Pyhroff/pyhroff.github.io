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
    aisec: {
        mcptox: {
            "aisec-input": "MCPTox · 485 attacks by other researchers",
            "aisec-output": "14.0% caught · 0 false alarms",
            "aisec-detail": "My structural detector flagged 68 of 485 attacks and none of 362 real tools. Run once, on v0.5.0 (November 2026).",
        },
        poisonbench: {
            "aisec-input": "MCP-Poison-Bench · 86 attacks by another researcher",
            "aisec-output": "14.0% caught",
            "aisec-detail": "My structural detector caught all 12 obvious metadata attacks, but none of the 74 documentation-style ones. Run once, on v0.5.0 (November 2026).",
        },
        holdout: {
            "aisec-input": "My own holdout · 54 attacks I wrote",
            "aisec-output": "57.4% caught · 0.03% false alarms",
            "aisec-detail": "My structural detector (v0.13.0) flagged 31 of 54 attacks and 1 of 3,974 real tools. I re-scored this set while changing the detector, so both numbers are optimistic.",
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

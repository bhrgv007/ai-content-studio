/* Shared runtime + global Model Settings modal for all 14 segregated AI Content Studio pages. */
window.CS = (() => {
  const PAGES = [
    { href: "/", id: "home", label: "Home", group: "core" },
    { href: "/orchestrator.html", id: "orchestrator", label: "Orchestrator", group: "core" },
    { href: "/qa.html", id: "qa", label: "QA Gate", group: "core" },
    { href: "/figure.html", id: "figure", label: "Figures", group: "core" },
    { href: "/imagebank.html", id: "imagebank", label: "Image Bank", group: "core" },
    { href: "/convert.html", id: "convert", label: "Convert", group: "core" },
    { href: "/jats.html", id: "jats", label: "JATS XML", group: "core" },
    { href: "/regulatory.html", id: "regulatory", label: "Regulatory", group: "core" },
    { href: "/courseware.html", id: "courseware", label: "Courseware", group: "labs" },
    { href: "/simulator.html", id: "simulator", label: "Simulator", group: "labs" },
    { href: "/widget.html", id: "widget", label: "Widget", group: "labs" },
    { href: "/audio.html", id: "audio", label: "Audio", group: "labs" },
    { href: "/ask.html", id: "ask", label: "Ask", group: "labs" },
    { href: "/canon.html", id: "canon", label: "Canon", group: "labs" },
    { href: "/narrator.html", id: "narrator", label: "Narrator", group: "labs" },
    { href: "/comic.html", id: "comic", label: "Comic", group: "labs" },
  ];

  const FORMATS_ACCEPT = ".docx,.pdf,.pptx,.epub,.html,.htm,.xml,.md,.txt,.json,.csv,.rst,.tex,.latex,.rtf";

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `API ${res.status}: ${url}`);
    return data;
  }

  function getLlmConfig() {
    try { return JSON.parse(localStorage.getItem("cs_llm_config") || "{}"); }
    catch { return {}; }
  }

  function saveLlmConfig(cfg) {
    localStorage.setItem("cs_llm_config", JSON.stringify(cfg));
  }

  function getActiveBook() {
    try { return JSON.parse(localStorage.getItem("cs_active_book") || "null"); }
    catch { return null; }
  }

  function setActiveBook(book) {
    if (book) localStorage.setItem("cs_active_book", JSON.stringify(book));
    else localStorage.removeItem("cs_active_book");
    updateSourceChip();
  }

  function readFileDataUrl(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result || ""));
      r.onerror = () => reject(new Error("Could not read file"));
      r.readAsDataURL(file);
    });
  }

  function downloadBlob(content, filename, mime = "application/octet-stream") {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function updateSourceChip() {
    const el = document.getElementById("source-chip");
    if (!el) return;
    const book = getActiveBook();
    el.textContent = book ? `${book.id} [${book.fingerprint}] active` : "No file loaded";
  }

  function openModelModal() {
    let modal = document.getElementById("cs-llm-modal");
    if (!modal) {
      modal = document.createElement("dialog");
      modal.id = "cs-llm-modal";
      modal.className = "box";
      modal.style.maxWidth = "560px";
      modal.style.width = "calc(100% - 2rem)";
      modal.innerHTML = `
        <div class="cw-creator__head">
          <h2>Model settings</h2>
          <button type="button" class="btn btn--small" id="cs-m-close">Close</button>
        </div>
        <p class="mono-small" style="margin-bottom:var(--space-sm)">Stored only in this browser. HTTPS allowlist enforced server-side (SSRF protected).</p>
        <div class="cw-form">
          <div><label class="field-label" for="cs-m-key">API key</label><input id="cs-m-key" class="input" style="width:100%" type="password" placeholder="sk-or-v1-..." autocomplete="off" /></div>
          <div><label class="field-label" for="cs-m-model">Model</label><input id="cs-m-model" class="input" style="width:100%" type="text" value="openai/gpt-4o-mini" /></div>
          <div><label class="field-label" for="cs-m-base">Base URL</label><input id="cs-m-base" class="input" style="width:100%" type="text" value="https://openrouter.ai/api/v1" /></div>
          <div class="cw-options">
            <button type="button" class="btn btn--primary btn--small" id="cs-m-save">Save key</button>
            <button type="button" class="btn btn--small" id="cs-m-test">Test connection</button>
            <span class="mono-small" id="cs-m-status" aria-live="polite"></span>
          </div>
        </div>
      `;
      document.body.appendChild(modal);
      modal.querySelector("#cs-m-close").addEventListener("click", () => modal.close());
      modal.querySelector("#cs-m-save").addEventListener("click", () => {
        const cfg = {
          api_key: modal.querySelector("#cs-m-key").value.trim(),
          model: modal.querySelector("#cs-m-model").value.trim() || "openai/gpt-4o-mini",
          base_url: modal.querySelector("#cs-m-base").value.trim() || "https://openrouter.ai/api/v1",
        };
        saveLlmConfig(cfg);
        modal.querySelector("#cs-m-status").textContent = cfg.api_key ? `Saved for ${cfg.model}.` : "Key cleared.";
      });
      modal.querySelector("#cs-m-test").addEventListener("click", async () => {
        const cfg = {
          api_key: modal.querySelector("#cs-m-key").value.trim(),
          model: modal.querySelector("#cs-m-model").value.trim() || "openai/gpt-4o-mini",
          base_url: modal.querySelector("#cs-m-base").value.trim() || "https://openrouter.ai/api/v1",
        };
        saveLlmConfig(cfg);
        modal.querySelector("#cs-m-status").textContent = "Testing…";
        try {
          const r = await api("/api/llm/test", { method: "POST", body: JSON.stringify({ llm_config: cfg }) });
          modal.querySelector("#cs-m-status").textContent = `Connected: ${r.model}`;
        } catch (err) {
          modal.querySelector("#cs-m-status").textContent = err.message;
        }
      });
    }
    const saved = getLlmConfig();
    modal.querySelector("#cs-m-key").value = saved.api_key || "";
    modal.querySelector("#cs-m-model").value = saved.model || "openai/gpt-4o-mini";
    modal.querySelector("#cs-m-base").value = saved.base_url || "https://openrouter.ai/api/v1";
    modal.querySelector("#cs-m-status").textContent = saved.api_key ? `Ready (${saved.model || "openai/gpt-4o-mini"})` : "No key saved yet.";
    modal.showModal();
  }

  function mountChrome(activeId) {
    const hdr = document.getElementById("cs-chrome");
    if (!hdr) return;
    hdr.innerHTML = `
      <a class="skip-link" href="#main">Skip to workspace</a>
      <header class="topbar">
        <div class="topbar__inner">
          <a class="brand" href="/" style="color:inherit;text-decoration:none">
            <span class="brand__mark" aria-hidden="true">CS</span>
            <span class="brand__name">AI Content Studio</span>
          </a>
          <div class="toolbar__actions">
            <button type="button" class="source-chip" id="cs-btn-models" style="cursor:pointer">Model key</button>
            <div class="source-chip" id="source-chip"></div>
          </div>
        </div>
      </header>
      <nav class="enginenav" aria-label="Studio pages">
        <div class="enginenav__inner" style="flex-wrap:nowrap;overflow-x:auto">
          ${PAGES.filter((p) => p.group === "core").map((p) => `<a href="${p.href}" class="tab ${p.id === activeId ? "is-selected" : ""}" style="text-decoration:none;display:inline-flex;align-items:center;white-space:nowrap;flex:0 0 auto">${esc(p.label)}</a>`).join("")}
          <span class="mono-small" style="display:inline-flex;align-items:center;padding:0 var(--space-sm);flex:0 0 auto">Labs:</span>
          ${PAGES.filter((p) => p.group === "labs").map((p) => `<a href="${p.href}" class="tab ${p.id === activeId ? "is-selected" : ""}" style="text-decoration:none;display:inline-flex;align-items:center;white-space:nowrap;flex:0 0 auto">${esc(p.label)}</a>`).join("")}
        </div>
      </nav>
    `;
    document.getElementById("cs-btn-models").addEventListener("click", openModelModal);
    updateSourceChip();
    if (!document.getElementById("cs-footer")) {
      const ftr = document.createElement("footer");
      ftr.id = "cs-footer";
      ftr.className = "shell";
      ftr.style.cssText = "margin-top:var(--space-xl);padding-top:var(--space-md);padding-bottom:var(--space-lg);border-top:var(--rule-hair) solid var(--color-ink);display:flex;flex-wrap:wrap;justify-content:space-between;gap:var(--space-sm)";
      ftr.innerHTML = `<span class="mono-small">AI Content Studio &nbsp;|&nbsp; 15 modular tools, 13 formats</span><div class="toolbar__actions"><a class="mono-small" href="/api/openapi.json" target="_blank" rel="noopener">OpenAPI 3.1</a><a class="mono-small" href="/api/infra/status" target="_blank" rel="noopener">System status</a><a class="mono-small" href="https://colab.research.google.com/github/bhrgv007/ai-content-studio/blob/main/ml/train_image_bank_colab.ipynb" target="_blank" rel="noopener">Colab trainer</a><a class="mono-small" href="https://github.com/bhrgv007/ai-content-studio" target="_blank" rel="noopener">GitHub</a></div>`;
      document.body.appendChild(ftr);
    }
  }

  return { esc, api, getLlmConfig, saveLlmConfig, getActiveBook, setActiveBook, readFileDataUrl, downloadBlob, mountChrome, openModelModal, FORMATS_ACCEPT };
})();

/* Shared runtime for all segregated AI Content Studio pages. */
window.CS = (() => {
  const PAGES = [
    { href: "/", id: "home", label: "Home" },
    { href: "/qa.html", id: "qa", label: "QA" },
    { href: "/figure.html", id: "figure", label: "Figures" },
    { href: "/convert.html", id: "convert", label: "Convert" },
    { href: "/jats.html", id: "jats", label: "JATS XML" },
    { href: "/courseware.html", id: "courseware", label: "Courseware" },
    { href: "/simulator.html", id: "simulator", label: "Simulator" },
    { href: "/audio.html", id: "audio", label: "Audio" },
    { href: "/ask.html", id: "ask", label: "Ask" },
    { href: "/canon.html", id: "canon", label: "Canon" },
    { href: "/widget.html", id: "widget", label: "Diagram Quiz" },
    { href: "/comic.html", id: "comic", label: "Comic" },
    { href: "/narrator.html", id: "narrator", label: "Narrator" },
    { href: "/regulatory.html", id: "regulatory", label: "Regulatory" },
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
    el.textContent = book ? `${book.id} [${book.fingerprint}] active` : "No file loaded: upload any source";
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
          <div class="source-chip" id="source-chip"></div>
        </div>
      </header>
      <nav class="enginenav" aria-label="Studio pages">
        <div class="enginenav__inner">
          ${PAGES.map((p) => `<a href="${p.href}" class="tab ${p.id === activeId ? "is-selected" : ""}" style="text-decoration:none;display:inline-flex;align-items:center">${esc(p.label)}</a>`).join("")}
        </div>
      </nav>
    `;
    updateSourceChip();
  }

  return { esc, api, getLlmConfig, saveLlmConfig, getActiveBook, setActiveBook, readFileDataUrl, downloadBlob, mountChrome, FORMATS_ACCEPT };
})();

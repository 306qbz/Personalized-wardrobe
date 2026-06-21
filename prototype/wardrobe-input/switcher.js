// Floating variant switcher. Identical across all three HTML files.
(function () {
  const VARIANTS = [
    { key: "A", name: "Photo-First",   file: "variant-a.html" },
    { key: "B", name: "Stepped Form",  file: "variant-b.html" },
    { key: "C", name: "AI-First",      file: "variant-c.html" },
  ];
  function currentKey() {
    const p = new URLSearchParams(location.search);
    return (p.get("variant") || "A").toUpperCase();
  }
  function go(key) {
    const v = VARIANTS.find(x => x.key === key);
    if (!v) return;
    location.href = v.file + "?variant=" + v.key;
  }
  function next(delta) {
    const idx = VARIANTS.findIndex(x => x.key === currentKey());
    const n = (idx + delta + VARIANTS.length) % VARIANTS.length;
    go(VARIANTS[n].key);
  }
  function render() {
    const cur = VARIANTS.find(x => x.key === currentKey()) || VARIANTS[0];
    const bar = document.createElement("div");
    bar.id = "prototype-switcher";
    bar.innerHTML = `
      <button data-act="prev" aria-label="previous variant"
              class="px-3 py-1 hover:text-white text-zinc-300">←</button>
      <span class="px-2">
        <span class="text-zinc-400">${cur.key}</span>
        <span class="text-white font-medium"> — ${cur.name}</span>
      </span>
      <button data-act="next" aria-label="next variant"
              class="px-3 py-1 hover:text-white text-zinc-300">→</button>
    `;
    bar.className = "fixed bottom-4 left-1/2 -translate-x-1/2 z-50 " +
      "flex items-center bg-zinc-900 text-zinc-100 rounded-full shadow-lg " +
      "text-sm font-mono select-none";
    document.body.appendChild(bar);
    bar.addEventListener("click", (e) => {
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.dataset.act === "prev") next(-1);
      if (btn.dataset.act === "next") next(+1);
    });
  }
  function keyHandler(e) {
    // Don't hijack arrow keys inside form fields
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
    if (e.key === "ArrowLeft")  { e.preventDefault(); next(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); next(+1); }
  }
  document.addEventListener("DOMContentLoaded", () => {
    render();
    document.addEventListener("keydown", keyHandler);
  });
})();

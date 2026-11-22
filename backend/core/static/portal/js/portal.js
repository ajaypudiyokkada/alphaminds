/* Staff portal behaviour: sidebar drawer, user menu, "More" sheet, toasts, credentials modal. No dependencies. */
(() => {
  "use strict";
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  /* Sidebar drawer (below 1024px) */
  const shell = document.querySelector(".portal-shell");
  const menuBtn = document.querySelector("[data-portal-open]");
  const setSidebar = open => {
    if (!shell) return;
    shell.classList.toggle("is-sidebar-open", open);
    if (menuBtn) menuBtn.setAttribute("aria-expanded", String(open));
  };
  $$("[data-portal-open]").forEach(b => b.addEventListener("click", () => setSidebar(true)));
  $$("[data-portal-close]").forEach(b => b.addEventListener("click", () => setSidebar(false)));
  $$(".portal-nav a").forEach(a => a.addEventListener("click", () => setSidebar(false)));

  /* User menu: close on outside click */
  const userMenu = document.querySelector(".portal-user");
  document.addEventListener("click", e => {
    if (userMenu && userMenu.open && !userMenu.contains(e.target)) userMenu.open = false;
  });

  /* "More" sheet (mobile) */
  const sheet = document.getElementById("portal-sheet");
  const setSheet = open => {
    if (!sheet) return;
    sheet.classList.toggle("is-open", open);
    $$("[data-sheet-open]").forEach(b => b.setAttribute("aria-expanded", String(open)));
    if (open) {
      const first = sheet.querySelector("a");
      if (first) first.focus();
    }
  };
  $$("[data-sheet-open]").forEach(b => b.addEventListener("click", () => setSheet(true)));
  $$("[data-sheet-close]").forEach(b => b.addEventListener("click", () => setSheet(false)));

  /* Toasts: coloured, auto-hide after 5s (paused while hovered or focused), close button */
  const dismiss = toast => {
    if (!toast || toast.classList.contains("is-leaving")) return;
    toast.classList.add("is-leaving");
    setTimeout(() => toast.parentNode && toast.parentNode.removeChild(toast), 260);
  };
  $$(".toast").forEach(toast => {
    let timer = null;
    const start = () => { timer = setTimeout(() => dismiss(toast), Number(toast.dataset.autohide || 5000)); };
    const stop = () => clearTimeout(timer);
    start();
    toast.addEventListener("mouseenter", stop);
    toast.addEventListener("mouseleave", () => { stop(); start(); });
    toast.addEventListener("focusin", stop);
    const close = toast.querySelector(".toast__close");
    if (close) close.addEventListener("click", () => dismiss(toast));
  });

  /* Credentials modal with Copy buttons */
  const modal = document.getElementById("portal-credentials");
  const closeModal = () => { if (modal) modal.classList.remove("is-open"); };
  if (modal) {
    modal.classList.add("is-open");
    const focusTarget = modal.querySelector("[data-modal-close]");
    if (focusTarget) focusTarget.focus();
    $$("[data-modal-close]", modal).forEach(b => b.addEventListener("click", closeModal));
    $$("[data-copy-target]", modal).forEach(btn => btn.addEventListener("click", async () => {
      const src = document.getElementById(btn.dataset.copyTarget);
      const text = src ? src.textContent.trim() : "";
      try {
        await navigator.clipboard.writeText(text);
      } catch (_) {
        const range = document.createRange();
        range.selectNodeContents(src);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        try { document.execCommand("copy"); } catch (__) { /* the text stays selected for a manual copy */ }
      }
      const label = btn.textContent;
      btn.textContent = "Copied";
      btn.classList.add("is-done");
      setTimeout(() => { btn.textContent = label; btn.classList.remove("is-done"); }, 1800);
    }));
  }

  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    setSidebar(false);
    setSheet(false);
    closeModal();
    if (userMenu) userMenu.open = false;
  });
})();

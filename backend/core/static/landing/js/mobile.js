(() => {
  "use strict";

  /* ── Sticky Enquire bar (CSS only shows it below 768px) ───────────────── */
  const bar = document.getElementById("sticky-cta");
  const hero = document.querySelector(".hero");
  if (bar && hero && "IntersectionObserver" in window) {
    const link = bar.querySelector("a");
    let heroPast = false;
    let blocked = false;                       // closing banner or footer on screen
    const apply = () => {
      const show = heroPast && !blocked;
      bar.classList.toggle("is-visible", show);
      bar.setAttribute("aria-hidden", String(!show));
      if (link) link.tabIndex = show ? 0 : -1;
    };
    new IntersectionObserver(([e]) => {
      heroPast = !e.isIntersecting && e.boundingClientRect.bottom <= 0;
      apply();
    }).observe(hero);
    const seen = new Set();
    const watch = new IntersectionObserver(entries => {
      entries.forEach(e => (e.isIntersecting ? seen.add(e.target) : seen.delete(e.target)));
      blocked = seen.size > 0;
      apply();
    });
    ["#enquire", ".site-footer"].forEach(sel => {
      const el = document.querySelector(sel);
      if (el) watch.observe(el);
    });
  }

  /* ── Pillars carousel dots (CSS scroll-snap does the swiping) ─────────── */
  const track = document.querySelector(".pillar-grid");
  const dotsEl = document.querySelector(".pillar-dots");
  if (track && dotsEl) {
    const cards = [...track.querySelectorAll(".pillar-card")];
    // distance from the snap position (scroll-padding edge) to a card's left edge
    const offsetOf = card =>
      card.getBoundingClientRect().left - track.getBoundingClientRect().left -
      (parseFloat(getComputedStyle(track).scrollPaddingLeft) || 0);
    const dots = cards.map((card, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("aria-label", `Show pillar ${i + 1} of ${cards.length}`);
      b.addEventListener("click", () => {
        track.scrollTo({ left: track.scrollLeft + offsetOf(cards[i]), behavior: "smooth" });
      });
      dotsEl.appendChild(b);
      return b;
    });
    let raf = 0;
    const update = () => {
      raf = 0;
      let best = 0, bd = Infinity;
      cards.forEach((c, i) => { const d = Math.abs(offsetOf(c)); if (d < bd) { bd = d; best = i; } });
      if (track.scrollLeft + track.clientWidth >= track.scrollWidth - 2) best = cards.length - 1;   // last card can't reach the start edge
      dots.forEach((d, i) => { d.classList.toggle("active", i === best); if (i === best) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current"); });
    };
    track.addEventListener("scroll", () => { if (!raf) raf = requestAnimationFrame(update); }, { passive: true });
    window.addEventListener("resize", update);
    update();
  }
})();

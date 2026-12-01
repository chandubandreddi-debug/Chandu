// Photography gallery: category filters + lightbox with keyboard / swipe navigation
(function () {
  const gallery = document.getElementById("gallery");
  const filtersEl = document.getElementById("filters");
  const lb = document.getElementById("lightbox");
  const lbImg = lb.querySelector("img");
  const lbCap = lb.querySelector(".caption");
  let visible = [];
  let current = 0;

  const categories = ["All", ...new Set(PHOTOS.map((p) => p.category))];
  filtersEl.innerHTML = categories
    .map((c, i) => `<button class="filter${i === 0 ? " active" : ""}" data-cat="${c}">${c}</button>`)
    .join("");

  function render(cat) {
    visible = cat === "All" ? PHOTOS : PHOTOS.filter((p) => p.category === cat);
    gallery.innerHTML = visible
      .map(
        (p, i) => `
        <figure data-index="${i}" style="animation-delay:${i * 40}ms">
          <img src="${p.src}" alt="${p.title}" loading="lazy" />
          <figcaption><small>${p.category}</small>${p.title}</figcaption>
        </figure>`
      )
      .join("");
  }

  filtersEl.addEventListener("click", (e) => {
    const btn = e.target.closest(".filter");
    if (!btn) return;
    filtersEl.querySelectorAll(".filter").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    render(btn.dataset.cat);
  });

  function show(i) {
    current = (i + visible.length) % visible.length;
    const p = visible[current];
    lbImg.src = p.src;
    lbImg.alt = p.title;
    lbCap.textContent = `${p.title} · ${p.category}  (${current + 1}/${visible.length})`;
  }
  function open(i) { show(i); lb.classList.add("open"); document.body.style.overflow = "hidden"; }
  function close() { lb.classList.remove("open"); document.body.style.overflow = ""; }

  gallery.addEventListener("click", (e) => {
    const fig = e.target.closest("figure");
    if (fig) open(+fig.dataset.index);
  });
  lb.querySelector(".lb-close").addEventListener("click", close);
  lb.querySelector(".lb-prev").addEventListener("click", () => show(current - 1));
  lb.querySelector(".lb-next").addEventListener("click", () => show(current + 1));
  lb.addEventListener("click", (e) => { if (e.target === lb) close(); });

  document.addEventListener("keydown", (e) => {
    if (!lb.classList.contains("open")) return;
    if (e.key === "Escape") close();
    if (e.key === "ArrowLeft") show(current - 1);
    if (e.key === "ArrowRight") show(current + 1);
  });

  let startX = null;
  lb.addEventListener("touchstart", (e) => (startX = e.touches[0].clientX), { passive: true });
  lb.addEventListener("touchend", (e) => {
    if (startX === null) return;
    const dx = e.changedTouches[0].clientX - startX;
    if (Math.abs(dx) > 50) show(current + (dx < 0 ? 1 : -1));
    startX = null;
  });

  render("All");
})();

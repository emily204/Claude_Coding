"use strict";
const $ = (s, r = document) => r.querySelector(s);
const view = $("#view");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const DEFAULT_CATEGORIES = ["Tops", "Bottoms", "Dresses", "Outerwear", "Knitwear", "Shoes", "Bags", "Accessories", "Activewear", "Swimwear"];

// Temporary search photo: lives only in this tab's memory until the user adds it to an item.
const state = { searchBlob: null, searchUrl: null, photoResults: null, facets: null, info: null, lastQuery: { q: "", category: "", color: "", brand: "" } };

function toast(msg, err) {
  const t = $("#toast");
  t.textContent = msg; t.className = "show" + (err ? " err" : "");
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.className = ""), err ? 4500 : 2200);
}
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let m = r.statusText;
    try { m = (await r.json()).detail || m; } catch {}
    throw new Error(typeof m === "string" ? m : "Something went wrong");
  }
  return r.json();
}
async function loadFacets() { state.facets = await api("/api/facets"); return state.facets; }
async function loadInfo() { if (!state.info) state.info = await api("/api/info"); return state.info; }
const money = (p) => (p == null ? "" : "$" + Number(p).toFixed(2));
const sub = (it) => [it.brand, it.category, it.color].filter(Boolean).map(esc).join(" · ");

// ------------------------------------------------------------- router
const routes = [
  [/^#\/?$/, home], [/^#\/add$/, addView], [/^#\/photo$/, photoView],
  [/^#\/item\/(\d+)/, itemView], [/^#\/edit\/(\d+)$/, editView],
];
let routeSeq = 0;
async function route() {
  routeSeq++;
  const h = location.hash || "#/";
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("on",
    (a.dataset.nav === "home" && h === "#/") || (a.dataset.nav === "add" && h === "#/add") || (a.dataset.nav === "photo" && h === "#/photo")));
  for (const [re, fn] of routes) {
    const m = h.match(re);
    if (m) { window.scrollTo(0, 0); try { await fn(...m.slice(1)); } catch (e) { view.innerHTML = `<div class="banner">${esc(e.message)}</div>`; } return; }
  }
  location.hash = "#/";
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------- cards
function card(it, opts = {}) {
  const img = it.images[0];
  let best = img;
  if (opts.bestImageId) best = it.images.find((i) => i.id === opts.bestImageId) || img;
  const badge = opts.tier ? `<span class="badge ${opts.tier}">${{ strong: "Close match", possible: "Possible match", weak: "Weak match" }[opts.tier]}</span>` : "";
  const cnt = it.images.length > 1 ? `<span class="count">${it.images.length} photos</span>` : "";
  const why = (it.why || []).map((w) => `<span class="chip">${esc(w)}</span>`).join("");
  const sim = opts.similarity != null ? `<div class="s">similarity ${(opts.similarity * 100).toFixed(0)}%</div>` : "";
  const href = `#/item/${it.id}` + (opts.bestImageId ? `?best=${opts.bestImageId}&sp=1` : "");
  return `<a class="card" href="${href}">
    <div class="ph">${best ? `<img loading="lazy" src="${best.thumb}" alt="${esc(it.name)}">` : "👚"}</div>${badge}${cnt}
    <div class="meta"><div class="t">${esc(it.name || "Untitled item")}</div><div class="s">${sub(it) || "&nbsp;"}</div>${sim}${why}</div></a>`;
}
function filterSelects(f, facets) {
  const opt = (arr, v, label) => `<option value="">${label}</option>` + arr.map((x) => `<option ${x === v ? "selected" : ""} value="${esc(x)}">${esc(x)}</option>`).join("");
  return `<div class="filters">
    <select id="f-category" aria-label="Category">${opt(facets.categories, f.category, "Category")}</select>
    <select id="f-color" aria-label="Color">${opt(facets.colors, f.color, "Color")}</select>
    <select id="f-brand" aria-label="Brand">${opt(facets.brands, f.brand, "Brand")}</select></div>`;
}

// ------------------------------------------------------------- home / text search
async function home() {
  const tok = routeSeq;
  const facets = await loadFacets();
  if (tok !== routeSeq) return;
  const f = state.lastQuery;
  view.innerHTML = `<h1>Find something</h1>
    <div class="searchbar"><input id="q" type="search" placeholder="e.g. black cropped leather jacket with silver zippers" value="${esc(f.q)}" autocomplete="off" enterkeyhint="search" aria-label="Search your wardrobe">
    <a class="btn primary" href="#/photo" title="Search by photo" aria-label="Search by photo">📷</a></div>
    ${filterSelects(f, facets)}
    <div id="understood" class="muted small"></div><div id="out"></div>`;
  let seq = 0, timer;
  const qEl = $("#q");
  const run = async () => {
    const my = ++seq;
    f.q = $("#q").value; f.category = $("#f-category").value; f.color = $("#f-color").value; f.brand = $("#f-brand").value;
    const qs = new URLSearchParams({ q: f.q, category: f.category, color: f.color, brand: f.brand });
    let data;
    try { data = await api("/api/search?" + qs); } catch (e) { toast(e.message, true); return; }
    if (my !== seq || !qEl.isConnected) return;
    const out = $("#out");
    $("#understood").textContent = data.query && data.understood && data.understood.length ? "Looking for: " + data.understood.join(", ") : "";
    if (!data.results.length) {
      const total = (await api("/api/items")).length;
      if (my !== seq || !qEl.isConnected) return;
      out.innerHTML = total === 0
        ? `<div class="empty"><p>Your wardrobe is empty.</p><a class="btn primary" href="#/add">Add your first item</a></div>`
        : `<div class="empty">Nothing matches${data.query ? ` “${esc(data.query)}”` : ""}${f.category || f.color || f.brand ? " with those filters" : ""}.<br>Try fewer words, or <a href="#/photo">search by photo</a>.</div>`;
      return;
    }
    out.innerHTML = `<div class="muted small">${data.results.length} item${data.results.length === 1 ? "" : "s"}</div><div class="grid">${data.results.map((it) => card(it)).join("")}</div>`;
  };
  const debounced = () => { clearTimeout(timer); timer = setTimeout(run, 180); };
  $("#q").addEventListener("input", debounced);
  ["category", "color", "brand"].forEach((k) => $("#f-" + k).addEventListener("change", run));
  run();
}

// ------------------------------------------------------------- photo picking widgets
function photoPicker(host, files, { multiple = true } = {}) {
  host.innerHTML = `<div class="row">
      <label class="btn" style="margin:0">📷 Take photo<input type="file" accept="image/*" capture="environment" hidden data-k="cam"></label>
      <label class="btn" style="margin:0">🖼 Choose photos<input type="file" accept="image/*" ${multiple ? "multiple" : ""} hidden data-k="pick"></label></div>
    <div class="photos"></div>`;
  const list = $(".photos", host);
  const draw = () => {
    list.innerHTML = "";
    files.forEach((f, i) => {
      const d = document.createElement("div"); d.className = "pv";
      d.innerHTML = `<img alt=""><button type="button" aria-label="Remove photo">×</button>`;
      d.querySelector("img").src = f._url || (f._url = URL.createObjectURL(f));
      d.querySelector("button").onclick = () => { files.splice(i, 1); draw(); };
      list.appendChild(d);
    });
  };
  host.addEventListener("change", (e) => {
    if (e.target.type !== "file") return;
    for (const f of e.target.files) files.push(f);
    e.target.value = ""; draw();
  });
  draw();
  return { draw };
}

const FIELDS = (v = {}, facets = { categories: [], brands: [], colors: [] }) => {
  const cats = [...new Set([...DEFAULT_CATEGORIES, ...facets.categories])];
  return `
  <label for="name">Name</label><input id="name" name="name" value="${esc(v.name)}" placeholder="e.g. Black leather moto jacket" autocomplete="off">
  <div class="two"><div><label for="category">Category</label><input id="category" name="category" list="cats" value="${esc(v.category)}" placeholder="Outerwear" autocomplete="off"></div>
  <div><label for="brand">Brand</label><input id="brand" name="brand" list="brands" value="${esc(v.brand)}" autocomplete="off"></div></div>
  <div class="two"><div><label for="color">Color</label><input id="color" name="color" list="colors" value="${esc(v.color)}" placeholder="black" autocomplete="off"></div>
  <div><label for="size">Size</label><input id="size" name="size" value="${esc(v.size)}" placeholder="M" autocomplete="off"></div></div>
  <label for="description">Description</label><textarea id="description" name="description" placeholder="cropped fit, silver zippers, belted hem…">${esc(v.description)}</textarea>
  <label for="notes">Notes</label><textarea id="notes" name="notes" placeholder="fits tight in shoulders, dry clean only…">${esc(v.notes)}</textarea>
  <details class="more" ${v.url || v.price != null || v.purchase_date ? "open" : ""}><summary>Listing &amp; purchase (optional)</summary>
    <label for="url">Listing URL</label><input id="url" name="url" type="url" inputmode="url" value="${esc(v.url)}" placeholder="https://…">
    <div class="two"><div><label for="price">Price</label><input id="price" name="price" inputmode="decimal" value="${v.price ?? ""}" placeholder="0.00"></div>
    <div><label for="purchase_date">Purchase date</label><input id="purchase_date" name="purchase_date" type="date" value="${esc(v.purchase_date)}"></div></div></details>
  <datalist id="cats">${cats.map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
  <datalist id="brands">${facets.brands.map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
  <datalist id="colors">${facets.colors.map((c) => `<option value="${esc(c)}">`).join("")}</datalist>`;
};

// ------------------------------------------------------------- add
async function addView() {
  const tok = routeSeq;
  const facets = await loadFacets();
  if (tok !== routeSeq) return;
  const files = [];
  view.innerHTML = `<h1>Add an item</h1><p class="muted small" style="margin-top:-6px">A photo is enough — you can fill in the details later.</p>
    <form id="f" novalidate><div id="picker"></div>${FIELDS({}, facets)}
    <div class="row end" style="margin-top:18px"><button class="btn primary grow" id="save">Save item</button></div></form>`;
  photoPicker($("#picker"), files);
  $("#f").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    files.forEach((f) => fd.append("photos", f, f.name || "photo.jpg"));
    if (!files.length && !String(fd.get("name")).trim()) { toast("Add a photo or a name first", true); return; }
    const b = $("#save"); b.disabled = true; b.innerHTML = `<span class="spinner"></span>Saving…`;
    try { const it = await api("/api/items", { method: "POST", body: fd }); toast("Saved"); location.hash = "#/item/" + it.id; }
    catch (err) { toast(err.message, true); b.disabled = false; b.textContent = "Save item"; }
  });
}

async function editView(id) {
  const tok = routeSeq;
  const [it, facets] = await Promise.all([api("/api/items/" + id), loadFacets()]);
  if (tok !== routeSeq) return;
  view.innerHTML = `<h1>Edit item</h1><form id="f" novalidate>${FIELDS(it, facets)}
    <div class="row" style="margin-top:18px"><a class="btn" href="#/item/${id}">Cancel</a><button class="btn primary grow" id="save">Save changes</button></div></form>`;
  $("#f").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/items/" + id, { method: "PUT", body: new FormData(e.target) }); toast("Saved"); location.hash = "#/item/" + id; }
    catch (err) { toast(err.message, true); }
  });
}

// ------------------------------------------------------------- item detail
async function itemView(id) {
  const tok = routeSeq;
  const it = await api("/api/items/" + id);
  if (tok !== routeSeq) return;
  const params = new URLSearchParams((location.hash.split("?")[1]) || "");
  const fromSearch = params.get("sp") === "1" && state.searchBlob;
  let cur = Math.max(0, it.images.findIndex((i) => i.id === Number(params.get("best"))));
  const facts = [["Brand", it.brand], ["Category", it.category], ["Color", it.color], ["Size", it.size], ["Price", money(it.price)], ["Purchased", it.purchase_date]]
    .filter(([, v]) => v);
  view.innerHTML = `<div class="row" style="margin-bottom:8px"><a href="#/" class="muted small">← Wardrobe</a></div>
  <div class="detail"><div class="gallery"><div class="big" id="big"></div><div class="thumbs" id="thumbs"></div>
    <div class="row" id="photoActs"></div></div>
  <div><h1>${esc(it.name || "Untitled item")}</h1>
    ${facts.length ? `<dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : `<p class="muted">No details yet — tap Edit to add some.</p>`}
    ${it.description ? `<h2>Description</h2><p style="white-space:pre-wrap;margin:0">${esc(it.description)}</p>` : ""}
    ${it.notes ? `<h2>Notes</h2><p style="white-space:pre-wrap;margin:0">${esc(it.notes)}</p>` : ""}
    ${it.url ? `<h2>Listing</h2><p style="margin:0"><a href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">${esc(it.url.replace(/^https?:\/\//, "").slice(0, 60))}</a></p>` : ""}
    <div class="row" style="margin-top:20px"><a class="btn primary" href="#/edit/${id}">Edit</a>
      <label class="btn" style="margin:0">＋ Add photos<input type="file" accept="image/*" multiple hidden id="addph"></label>
      <label class="btn" style="margin:0">📷<input type="file" accept="image/*" capture="environment" hidden id="addcam"></label>
      <button class="btn danger" id="del">Delete</button></div>
    ${fromSearch ? `<div class="banner info" style="margin-top:16px">This is the photo you searched with. <button class="btn small" id="addsp" style="margin-left:6px">Add it to this item</button></div>` : ""}
  </div></div>`;
  const drawGallery = () => {
    const im = it.images[cur];
    $("#big").innerHTML = im ? `<img src="${im.url}" alt="${esc(it.name)}">` : `<div class="empty">No photos yet</div>`;
    $("#thumbs").innerHTML = it.images.length > 1 ? it.images.map((x, i) => `<button class="${i === cur ? "on" : ""}" data-i="${i}" aria-label="Photo ${i + 1}"><img src="${x.thumb}" alt=""></button>`).join("") : "";
    $("#photoActs").innerHTML = im ? `${cur > 0 ? `<button class="btn small" id="mkp">Make main photo</button>` : ""}<button class="btn small danger" id="rmp">Remove this photo</button>` : "";
    $("#mkp")?.addEventListener("click", async () => { Object.assign(it, await api(`/api/photos/${im.id}/primary`, { method: "POST" })); cur = 0; drawGallery(); toast("Main photo updated"); });
    $("#rmp")?.addEventListener("click", async () => {
      if (!confirm("Remove this photo?")) return;
      Object.assign(it, await api(`/api/photos/${im.id}`, { method: "DELETE" })); cur = 0; drawGallery();
    });
  };
  $("#thumbs").addEventListener("click", (e) => { const b = e.target.closest("button[data-i]"); if (b) { cur = +b.dataset.i; drawGallery(); } });
  drawGallery();
  const upload = async (files) => {
    if (!files.length) return;
    const fd = new FormData(); [...files].forEach((f) => fd.append("photos", f, f.name || "photo.jpg"));
    toast("Uploading…");
    try { Object.assign(it, await api(`/api/items/${id}/photos`, { method: "POST", body: fd })); cur = it.images.length - 1; drawGallery(); toast("Photo added"); }
    catch (e) { toast(e.message, true); }
  };
  $("#addph").onchange = (e) => { upload(e.target.files); e.target.value = ""; };
  $("#addcam").onchange = (e) => { upload(e.target.files); e.target.value = ""; };
  $("#addsp")?.addEventListener("click", async () => { await upload([new File([state.searchBlob], "search.jpg", { type: "image/jpeg" })]); $("#addsp").closest(".banner").remove(); });
  $("#del").onclick = async () => {
    if (!confirm(`Delete “${it.name || "this item"}” and its ${it.images.length} photo(s)? This can't be undone.`)) return;
    await api("/api/items/" + id, { method: "DELETE" }); toast("Deleted"); location.hash = "#/";
  };
}

// ------------------------------------------------------------- cropper
function mountCropper(host, url) {
  host.innerHTML = `<div class="crop-stage"><div class="crop-wrap"><img alt="Your photo"><div class="crop-box"><i class="tl"></i><i class="tr"></i><i class="bl"></i><i class="br"></i></div></div></div>`;
  const wrap = $(".crop-wrap", host), img = $("img", host), box = $(".crop-box", host);
  let r = { x: 0, y: 0, w: 1, h: 1 }; // in displayed px
  const MIN = 48;
  const apply = () => { Object.assign(box.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" }); };
  const reset = () => { const W = img.clientWidth, H = img.clientHeight, m = Math.min(W, H) * 0.06; r = { x: m, y: m, w: W - 2 * m, h: H - 2 * m }; apply(); };
  img.onload = reset; img.src = url;
  window.addEventListener("resize", () => img.complete && reset(), { once: true });
  let drag = null;
  box.addEventListener("pointerdown", (e) => {
    const h = e.target.closest("i");
    drag = { mode: h ? h.className : "move", sx: e.clientX, sy: e.clientY, r: { ...r } };
    box.setPointerCapture(e.pointerId); e.preventDefault();
  });
  box.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const W = img.clientWidth, H = img.clientHeight, dx = e.clientX - drag.sx, dy = e.clientY - drag.sy, o = drag.r;
    let { x, y, w, h } = o;
    if (drag.mode === "move") { x = Math.min(Math.max(0, o.x + dx), W - o.w); y = Math.min(Math.max(0, o.y + dy), H - o.h); }
    else {
      let x1 = o.x, y1 = o.y, x2 = o.x + o.w, y2 = o.y + o.h;
      if (drag.mode.includes("l")) x1 = Math.min(Math.max(0, o.x + dx), x2 - MIN);
      if (drag.mode.includes("r")) x2 = Math.max(Math.min(W, x2 + dx), x1 + MIN);
      if (drag.mode.includes("t")) y1 = Math.min(Math.max(0, o.y + dy), y2 - MIN);
      if (drag.mode.includes("b")) y2 = Math.max(Math.min(H, y2 + dy), y1 + MIN);
      x = x1; y = y1; w = x2 - x1; h = y2 - y1;
    }
    r = { x, y, w, h }; apply();
  });
  const end = () => (drag = null);
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
  const toBlob = (full) => new Promise((res) => {
    const s = img.naturalWidth / img.clientWidth;
    const c = full ? { x: 0, y: 0, w: img.naturalWidth, h: img.naturalHeight } : { x: r.x * s, y: r.y * s, w: r.w * s, h: r.h * s };
    const k = Math.min(1, 1024 / Math.max(c.w, c.h));
    const cv = document.createElement("canvas"); cv.width = Math.max(1, Math.round(c.w * k)); cv.height = Math.max(1, Math.round(c.h * k));
    cv.getContext("2d").drawImage(img, c.x, c.y, c.w, c.h, 0, 0, cv.width, cv.height);
    cv.toBlob(res, "image/jpeg", 0.9);
  });
  return { reset, toBlob, isFull: () => r.w >= img.clientWidth * 0.9 && r.h >= img.clientHeight * 0.9 };
}

// ------------------------------------------------------------- photo search
async function photoView() {
  const tok = routeSeq;
  const [facets, info] = await Promise.all([loadFacets(), loadInfo()]);
  if (tok !== routeSeq) return;
  const f = state.lastQuery;
  view.innerHTML = `<h1>Search by photo</h1>
    ${info.photo_search ? "" : `<div class="banner">Photo search needs the visual model. Run <code>python setup_model.py</code> once, then restart the app. Text search works meanwhile.</div>`}
    <p class="muted small" style="margin-top:-6px">Take or choose a photo of a garment. Crop out anything else in the frame. Your search photo is not saved unless you add it to an item.</p>
    <div class="row"><label class="btn primary" style="margin:0">📷 Take photo<input type="file" accept="image/*" capture="environment" hidden id="cam"></label>
    <label class="btn" style="margin:0">🖼 Choose photo<input type="file" accept="image/*" hidden id="pick"></label></div>
    <div id="cropArea" style="margin-top:14px"></div><div id="out"></div>`;
  const start = (file) => {
    if (!file) return;
    if (state.searchUrl) URL.revokeObjectURL(state.searchUrl);
    state.searchUrl = URL.createObjectURL(file); state.searchBlob = null; state.photoResults = null; $("#out").innerHTML = "";
    showCrop();
  };
  const showCrop = () => {
    const area = $("#cropArea");
    area.innerHTML = `<div id="cropHost"></div><p class="muted small">Drag the box to frame just the garment.</p>
      ${filterSelects(f, facets)}
      <div class="row"><button class="btn primary grow" id="go">Find matches</button><button class="btn" id="whole">Use whole photo</button></div>`;
    const c = mountCropper($("#cropHost"), state.searchUrl);
    const go = async (full) => {
      const blob = await c.toBlob(full); state.searchBlob = blob;
      f.category = $("#f-category").value; f.color = $("#f-color").value; f.brand = $("#f-brand").value;
      $("#out").innerHTML = `<p class="muted"><span class="spinner"></span>Comparing with every saved photo…</p>`;
      try {
        const qs = new URLSearchParams({ category: f.category, color: f.color, brand: f.brand });
        state.photoResults = await api("/api/search/photo?" + qs, { method: "POST", body: blob, headers: { "Content-Type": "image/jpeg" } });
        showResults();
      } catch (e) { $("#out").innerHTML = `<div class="banner">${esc(e.message)}</div>`; }
    };
    $("#go").onclick = () => go(false); $("#whole").onclick = () => go(true);
  };
  const showResults = () => {
    const d = state.photoResults; if (!d) return;
    const banner = d.message ? `<div class="banner ${d.weak ? "" : "info"}">${esc(d.message)}</div>` : "";
    const top = d.results.filter((r) => r.tier !== "weak");
    const rest = d.results.filter((r) => r.tier === "weak");
    $("#out").innerHTML = `<h2>Closest matches</h2>${banner}
      ${d.results.length ? `<div class="grid">${top.map((it) => card(it, { tier: it.tier, similarity: it.similarity, bestImageId: it.best_image_id })).join("")}</div>
      ${rest.length ? `<h2 class="muted">${top.length ? "Weaker matches" : "Most similar (weak)"}</h2><div class="grid">${rest.slice(0, top.length ? 4 : 6).map((it) => card(it, { tier: it.tier, similarity: it.similarity, bestImageId: it.best_image_id })).join("")}</div>` : ""}
      <p class="muted small">Ranked by each item's best-matching photo. Tap a result to see all its photos.</p>` : ""}`;
    $("#out").scrollIntoView({ behavior: "smooth", block: "start" });
  };
  $("#cam").onchange = (e) => start(e.target.files[0]);
  $("#pick").onchange = (e) => start(e.target.files[0]);
  if (state.searchUrl) { showCrop(); if (state.photoResults) showResults(); }
}

route();

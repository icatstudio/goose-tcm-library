// Goose TCM Library — one page that renders the book: a table of contents from pages/index.json and one Markdown
// page (pages/<section>/<slug>.md) at a time. The parsers and renderers are pure functions so `node --test test/`
// can check them without a browser. No build step, no library: the Markdown subset is the one the posting tool writes.
(function () {
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---- front matter: `key: value` lines between two `---` lines, nothing nested ----
  function splitFrontMatter(text) {
    const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
    if (!m) return { meta: {}, body: text };
    const meta = {};
    for (const line of m[1].split(/\r?\n/)) {
      const kv = /^([A-Za-z_][\w-]*):\s*(.*)$/.exec(line);
      if (kv) meta[kv[1]] = kv[2].trim();
    }
    return { meta, body: text.slice(m[0].length) };
  }

  // ---- inline Markdown: image, link, bold, italic, code. Escaped first, so no raw HTML gets through ----
  function inline(s, base) {
    let out = esc(s);
    out = out.replace(/`([^`]+)`/g, (_, c) => `<code>${c}</code>`);
    out = out.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, src) => `<img src="${resolve(src, base)}" alt="${alt}" loading="lazy">`);
    out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, t, u) => `<a href="${resolve(u, base)}" rel="noopener">${t}</a>`);
    out = out.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
    out = out.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<i>$2</i>");
    return out;
  }
  // relative image/link paths are read from the page's own folder (pages/<section>/<slug>/)
  const resolve = (u, base) => (/^(https?:|\/|#|mailto:)/.test(u) || !base) ? u : `${base}/${u}`;

  // ---- block Markdown: headings, paragraphs, ordered/unordered lists (loose or tight), quotes, rules ----
  function render(body, base) {
    const lines = body.replace(/\r/g, "").split("\n");
    const out = [];
    let para = [], list = null, quote = [];
    const flushPara = () => { if (para.length) { out.push(`<p>${inline(para.join(" "), base)}</p>`); para = []; } };
    const flushList = () => { if (list) { out.push(`<${list.tag}>${list.items.map(i => `<li>${inline(i.join(" "), base)}</li>`).join("")}</${list.tag}>`); list = null; } };
    const flushQuote = () => { if (quote.length) { out.push(`<blockquote><p>${inline(quote.join(" "), base)}</p></blockquote>`); quote = []; } };
    const flushAll = () => { flushPara(); flushList(); flushQuote(); };
    for (const raw of lines) {
      const line = raw.trimEnd();
      let m;
      if (!line.trim()) { flushPara(); flushQuote(); continue; }          // a blank line does not close a list (loose lists)
      if ((m = /^(#{1,6})\s+(.*)$/.exec(line))) { flushAll(); const h = Math.min(m[1].length + 1, 6); out.push(`<h${h}>${inline(m[2], base)}</h${h}>`); continue; }
      if (/^(-{3,}|\*{3,})$/.test(line.trim())) { flushAll(); out.push("<hr>"); continue; }
      if ((m = /^>\s?(.*)$/.exec(line))) { flushPara(); flushList(); quote.push(m[1]); continue; }
      if ((m = /^(\d+)\.\s+(.*)$/.exec(line))) { flushPara(); flushQuote(); if (!list || list.tag !== "ol") { flushList(); list = { tag: "ol", items: [] }; } list.items.push([m[2]]); continue; }
      if ((m = /^[-*]\s+(.*)$/.exec(line))) { flushPara(); flushQuote(); if (!list || list.tag !== "ul") { flushList(); list = { tag: "ul", items: [] }; } list.items.push([m[1]]); continue; }
      if (list && !para.length && !quote.length) { list.items[list.items.length - 1].push(line.trim()); continue; }   // continuation of a list item
      flushList(); flushQuote(); para.push(line.trim());
    }
    flushAll();
    return out.join("\n");
  }

  // plain words of a Markdown body, for search and for the verbatim test
  const plain = body => body.replace(/!\[[^\]]*\]\([^)]*\)/g, " ").replace(/[*_`#>]/g, "").replace(/\s+/g, " ").trim();

  const fmtDate = iso => { const d = new Date(iso + "T00:00:00Z"); return isNaN(d) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }); };
  function stampHtml(meta) {
    if (!meta.added) return "";
    const upd = meta.updated && meta.updated !== meta.added ? ` · updated ${esc(fmtDate(meta.updated))}` : "";
    return `<div class="stamp">Added ${esc(fmtDate(meta.added))}${upd}</div>`;
  }
  function figureHtml(meta, base) {
    if (!meta.image) return "";
    return `<figure class="hero"><img src="${resolve(meta.image, base)}" alt="${esc(meta.alt || meta.title || "")}">${meta.caption ? `<figcaption>${esc(meta.caption)}</figcaption>` : ""}</figure>`;
  }
  function pageHtml(id, text) {
    const { meta, body } = splitFrontMatter(text);
    const base = `pages/${id}`;
    return { meta, html: `${figureHtml(meta, base)}${stampHtml(meta)}<div class="prose">${render(body, base)}</div>` };
  }

  // table of contents: sections in their given order, pages by `order` then title (never by date)
  function tocHtml(index, current) {
    return index.sections.map(s => `<section class="toc-section"><h3>${esc(s.title)}</h3><ol>${s.pages.map(p =>
      `<li><a href="#${esc(p.id)}"${p.id === current ? ' aria-current="page"' : ""}>${esc(p.title)}</a></li>`).join("")}</ol></section>`).join("");
  }
  function homeHtml(index) {
    const n = index.sections.reduce((a, s) => a + s.pages.length, 0);
    return `<p class="count"><b>${n}</b> page${n === 1 ? "" : "s"} in <b>${index.sections.length}</b> section${index.sections.length === 1 ? "" : "s"}</p>` +
      index.sections.map(s => `<section class="home-section"><h2>${esc(s.title)}</h2><ul class="cards">${s.pages.map(p =>
        `<li><a href="#${esc(p.id)}"><b>${esc(p.title)}</b>${p.summary ? `<span>${esc(p.summary)}</span>` : ""}<small>Added ${esc(fmtDate(p.added))}</small></a></li>`).join("")}</ul></section>`).join("");
  }

  if (typeof module !== "undefined") module.exports = { splitFrontMatter, render, plain, pageHtml, tocHtml, homeHtml, stampHtml, figureHtml, esc };
  if (typeof document === "undefined") return;

  // ---- browser side ----
  const $ = id => document.getElementById(id);
  const main = $("page"), toc = $("toc"), search = $("search"), results = $("results");
  const SITE = document.title;
  let index = null;
  const bodies = new Map();

  async function loadText(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.text();
  }
  const allPages = () => index.sections.flatMap(s => s.pages.map(p => ({ ...p, section: s.title })));
  const pageText = async p => { if (!bodies.has(p.id)) bodies.set(p.id, await loadText(`pages/${p.id}.md`)); return bodies.get(p.id); };

  async function route() {
    const id = decodeURIComponent(location.hash.replace(/^#/, ""));
    const p = allPages().find(x => x.id === id);
    toc.innerHTML = tocHtml(index, p ? p.id : "");
    $("tocbox").open = window.innerWidth >= 900 || !p;
    if (!p) {
      $("eyebrow").textContent = SITE; $("title").textContent = "Contents"; document.title = SITE;
      main.innerHTML = homeHtml(index);
      main.className = "home";
      return;
    }
    try {
      const { meta, html } = pageHtml(p.id, await pageText(p));
      $("eyebrow").textContent = `${SITE} · ${p.section}`;
      $("title").textContent = meta.title || p.title;
      document.title = `${meta.title || p.title} · ${SITE}`;
      main.innerHTML = html;
      main.className = "article";
      window.scrollTo(0, 0);
    } catch (err) {
      main.innerHTML = `<p class="empty">This page did not load (${esc(err.message)}).</p>`;
    }
  }

  // search: titles and summaries at once, page bodies fetched on the first search and kept
  let searchSeq = 0;
  async function doSearch() {
    const q = search.value.trim().toLowerCase();
    const seq = ++searchSeq;
    if (q.length < 2) { results.hidden = true; results.innerHTML = ""; return; }
    const pages = allPages();
    await Promise.all(pages.map(p => pageText(p).catch(() => "")));
    if (seq !== searchSeq) return;
    const hits = pages.map(p => {
      const text = plain(splitFrontMatter(bodies.get(p.id) || "").body);
      const hay = `${p.title} ${p.summary || ""} ${text}`.toLowerCase();
      const at = hay.indexOf(q);
      if (at < 0) return null;
      const t = text.toLowerCase().indexOf(q);
      const snip = t < 0 ? (p.summary || "") : `…${text.slice(Math.max(0, t - 60), t + 90)}…`;
      return `<li><a href="#${esc(p.id)}"><b>${esc(p.title)}</b> <small>${esc(p.section)}</small><span>${esc(snip)}</span></a></li>`;
    }).filter(Boolean);
    results.innerHTML = hits.length ? `<ul>${hits.join("")}</ul>` : `<p class="empty">No page mentions “${esc(q)}”.</p>`;
    results.hidden = false;
  }
  search.addEventListener("input", doSearch);
  results.addEventListener("click", () => { search.value = ""; results.hidden = true; });

  loadText("pages/index.json").then(t => { index = JSON.parse(t); window.addEventListener("hashchange", route); return route(); })
    .catch(err => { main.innerHTML = `<p class="empty">The contents did not load (${esc(err.message)}).</p>`; });
})();

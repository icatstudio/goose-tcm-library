// node --test test/ — the index matches the pages on disk, the Kidney page renders, and its words are the ticket's words.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const book = require('../book.js');

const ROOT = path.join(__dirname, '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const index = JSON.parse(read('pages/index.json'));
const norm = s => s.replace(/\s+/g, ' ').trim();

test('every page in the index has a Markdown file, and its hero image exists', () => {
  assert.ok(index.sections.length >= 1);
  for (const s of index.sections) for (const p of s.pages) {
    assert.equal(p.id, `${s.id}/${p.slug}`);
    assert.ok(fs.existsSync(path.join(ROOT, `pages/${p.id}.md`)), `${p.id}.md`);
    if (p.image) assert.ok(fs.existsSync(path.join(ROOT, `pages/${p.id}/${p.image}`)), `${p.id}/${p.image}`);
  }
});

test('every Markdown file under pages/ is in the index (no orphan pages)', () => {
  const ids = new Set(index.sections.flatMap(s => s.pages.map(p => p.id)));
  for (const d of fs.readdirSync(path.join(ROOT, 'pages'), { withFileTypes: true })) {
    if (!d.isDirectory()) continue;
    for (const f of fs.readdirSync(path.join(ROOT, 'pages', d.name))) if (f.endsWith('.md')) assert.ok(ids.has(`${d.name}/${f.slice(0, -3)}`), `${d.name}/${f}`);
  }
});

test('the Kidney page: ten numbered lines, hero image, date stamp, and the words are the ticket text verbatim', () => {
  const text = read('pages/organs/the-kidney.md');
  const { meta, html } = book.pageHtml('organs/the-kidney', text);
  assert.equal(meta.title, 'The Kidney');
  assert.equal((html.match(/<li>/g) || []).length, 10);
  assert.equal((html.match(/<ol>/g) || []).length, 1);
  assert.ok(html.includes('src="pages/organs/the-kidney/img/kidney-organ-functions.jpg"'));
  assert.ok(html.includes('Added 29 Nov 2026'));
  assert.ok(html.includes('<b>DIRECT HIT.</b>'));
  const verbatim = read('test/the-kidney.verbatim.txt');
  const { body } = book.splitFrontMatter(text);
  assert.equal(norm(book.plain(body)), norm(verbatim));
  // the rendered HTML, with the list markers written back as "1. " and the tags stripped, is the ticket text word for word
  const shown = html.replace(/<figure[\s\S]*?<\/figure>/, '').replace(/<div class="stamp">.*?<\/div>/, '')
    .replace(/<ol>([\s\S]*?)<\/ol>/g, (_, inner) => { let n = 0; return inner.replace(/<li>/g, () => ` ${++n}. `); })
    .replace(/<[^>]+>/g, ' ')
    .replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
  assert.equal(norm(shown), norm(verbatim));
});

test('Markdown subset: headings, loose lists with continuation lines, quotes, links, images, escaping', () => {
  const html = book.render('# Title\n\nPara *one* and **two**.\n\n1. first\nstill first\n\n2. second\n\n- a\n- b\n\n> quote\n\n[x](https://e.com) ![p](img/a.jpg) <script>', 'pages/s/p');
  assert.ok(html.includes('<h2>Title</h2>'));
  assert.ok(html.includes('<p>Para <i>one</i> and <b>two</b>.</p>'));
  assert.ok(html.includes('<ol><li>first still first</li><li>second</li></ol>'));
  assert.ok(html.includes('<ul><li>a</li><li>b</li></ul>'));
  assert.ok(html.includes('<blockquote><p>quote</p></blockquote>'));
  assert.ok(html.includes('<a href="https://e.com" rel="noopener">x</a>'));
  assert.ok(html.includes('<img src="pages/s/p/img/a.jpg" alt="p"'));
  assert.ok(html.includes('&lt;script&gt;') && !html.includes('<script>'));
});

test('table of contents keeps the book order, not the date order', () => {
  const idx = { sections: [{ id: 's', title: 'S', pages: [{ id: 's/b', title: 'B', added: '2026-01-01' }, { id: 's/a', title: 'A', added: '2026-12-01' }] }] };
  const toc = book.tocHtml(idx, 's/a');
  assert.ok(toc.indexOf('#s/b') < toc.indexOf('#s/a'));
  assert.ok(toc.includes('href="#s/a" aria-current="page"'));
});

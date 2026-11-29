#!/usr/bin/env python3
"""Goose TCM Library — the posting tool. Content only.

It writes Markdown pages and their images under pages/ in its own clone of the site repo, rebuilds pages/index.json,
commits and pushes; GitHub Pages then serves the change. It refuses to commit when anything outside pages/ changed,
so layout, theme and code stay with devops.

  book.py add     --section organs --title "The Kidney" [--slug the-kidney] [--body FILE|-] [--image FILE]
                  [--caption TEXT] [--alt TEXT] [--summary TEXT] [--order N]
  book.py edit    organs/the-kidney [--title TEXT] [--body FILE|-] [--image FILE] [--caption TEXT] [--alt TEXT]
                  [--summary TEXT] [--order N] [--section other]
  book.py remove  organs/the-kidney
  book.py section organs "Organs"            # add a section, or rename one
  book.py list
  book.py index                              # rebuild pages/index.json from the pages, publish nothing
  book.py reset                              # discard uncommitted changes in the clone after a refused run
  Any publishing command takes --no-push (commit locally, look, push later with `git push` in the clone).

The body is Markdown: headings (#, ##), paragraphs, numbered and bulleted lists, **bold**, *italic*, [links](url),
![images](img/file.jpg) and > quotes. `--body -` reads it from stdin. The page's own images live in
pages/<section>/<slug>/img/ and are referenced as img/<file>.

Environment: BOOK_REPO (the clone, default ~/dev/goose-tcm-library-tower),
             BOOK_KEY  (deploy key, default ~/secrets/goose-tcm-library-deploy.key; empty = your own ssh keys),
             BOOK_REMOTE (default git@github.com:icatstudio/goose-tcm-library.git).
"""
import argparse, datetime, json, os, re, shutil, subprocess, sys, unicodedata

REPO = os.path.expanduser(os.environ.get("BOOK_REPO", "~/dev/goose-tcm-library-tower"))
KEY = os.path.expanduser(os.environ.get("BOOK_KEY", "~/secrets/goose-tcm-library-deploy.key"))
REMOTE = os.environ.get("BOOK_REMOTE", "git@github.com:icatstudio/goose-tcm-library.git")
SITE = os.environ.get("BOOK_URL", "https://icatstudio.github.io/goose-tcm-library/")
AUTHOR = "Goose Tower <tower@users.noreply.github.com>"
PAGES = "pages"
META_KEYS = ["title", "summary", "added", "updated", "order", "image", "caption", "alt"]


def die(msg, code=2):
    print(f"book: {msg}", file=sys.stderr)
    sys.exit(code)


def git(*args, check=True, capture=True):
    env = dict(os.environ)
    if KEY and os.path.exists(KEY):
        env["GIT_SSH_COMMAND"] = f"ssh -i {KEY} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
    r = subprocess.run(["git", "-C", REPO, *args], env=env, text=True,
                       stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture else None)
    if check and r.returncode:
        die(f"git {' '.join(args)} failed:\n{(r.stdout or '').strip()}")
    # rstrip only: `git status --porcelain` lines start with the status columns, a leading space is part of them
    return (r.stdout or "").rstrip("\n")


def ensure_repo():
    if not os.path.isdir(os.path.join(REPO, ".git")):
        os.makedirs(os.path.dirname(REPO), exist_ok=True)
        env = dict(os.environ)
        if KEY and os.path.exists(KEY):
            env["GIT_SSH_COMMAND"] = f"ssh -i {KEY} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
        r = subprocess.run(["git", "clone", "-q", REMOTE, REPO], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode:
            die(f"clone failed:\n{r.stdout.strip()}")
    if git("status", "--porcelain"):
        die(f"the clone at {REPO} has uncommitted changes (a refused or interrupted run); `book.py reset` discards them")
    git("pull", "-q", "--ff-only")


# ---- front matter ----
def split_fm(text):
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if kv:
            meta[kv.group(1)] = kv.group(2).strip()
    return meta, text[m.end():]


def join_fm(meta, body):
    lines = [f"{k}: {meta[k]}" for k in META_KEYS if meta.get(k) not in (None, "")]
    lines += [f"{k}: {v}" for k, v in meta.items() if k not in META_KEYS and v not in (None, "")]
    return "---\n" + "\n".join(lines) + "\n---\n" + body.rstrip("\n") + "\n"


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "page"


def today():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def pdir(section, slug):
    return os.path.join(REPO, PAGES, section)


def ppath(section, slug):
    return os.path.join(REPO, PAGES, section, slug + ".md")


def read_body(arg):
    if arg is None:
        return None
    if arg == "-":
        return sys.stdin.read()
    with open(arg, encoding="utf-8") as f:
        return f.read()


def check_meta(meta):
    for k, v in meta.items():
        if "\n" in str(v):
            die(f"front matter '{k}' may not contain a line break")


# ---- the index: sections in sections.json order, pages by order then title (never by date) ----
def load_sections():
    p = os.path.join(REPO, PAGES, "sections.json")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f).get("sections", [])


def save_sections(sections):
    with open(os.path.join(REPO, PAGES, "sections.json"), "w", encoding="utf-8") as f:
        json.dump({"sections": sections}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def build_index():
    sections = load_sections()
    known = {s["id"] for s in sections}
    root = os.path.join(REPO, PAGES)
    for d in sorted(os.listdir(root)):
        if os.path.isdir(os.path.join(root, d)) and d not in known and any(f.endswith(".md") for f in os.listdir(os.path.join(root, d))):
            sections.append({"id": d, "title": d.replace("-", " ").capitalize()})   # a page in an unlisted section still shows
    out = []
    for s in sections:
        sdir = os.path.join(root, s["id"])
        pages = []
        if os.path.isdir(sdir):
            for f in sorted(os.listdir(sdir)):
                if not f.endswith(".md"):
                    continue
                with open(os.path.join(sdir, f), encoding="utf-8") as fh:
                    meta, _ = split_fm(fh.read())
                slug = f[:-3]
                entry = {"id": f"{s['id']}/{slug}", "slug": slug, "title": meta.get("title", slug)}
                for k in ("summary", "added", "updated", "image", "caption", "alt"):
                    if meta.get(k):
                        entry[k] = meta[k]
                try:
                    entry["order"] = int(meta.get("order", ""))
                except ValueError:
                    pass
                pages.append(entry)
        pages.sort(key=lambda p: (p.get("order", 10**6), p["title"].lower()))
        out.append({"id": s["id"], "title": s["title"], "pages": pages})
    index = {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "sections": out}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return index


# ---- publish: only pages/ may change ----
def publish(message, no_push):
    changed = [l[3:].split(" -> ")[-1].strip('"') for l in git("status", "--porcelain").splitlines() if l.strip()]
    outside = [c for c in changed if not c.startswith(PAGES + "/")]
    if outside:
        die(f"refusing: changes outside {PAGES}/ — {', '.join(outside)}. Nothing committed; the tree at {REPO} is left as is.")
    if not changed:
        print("book: nothing changed")
        return
    git("add", "-A", PAGES)
    git("-c", f"user.name={AUTHOR.split(' <')[0]}", "-c", f"user.email={AUTHOR.split('<')[1][:-1]}", "commit", "-q", "-m", message)
    if no_push:
        print(f"book: committed in {REPO}, not pushed")
        return
    git("push", "-q")
    print(f"book: pushed. GitHub Pages rebuilds in about a minute.")


def put_image(section, slug, src):
    if not os.path.isfile(src):
        die(f"image not found: {src}")
    ext = os.path.splitext(src)[1].lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"):
        die(f"image type {ext} not accepted")
    name = slugify(os.path.splitext(os.path.basename(src))[0]) + ext
    dst = os.path.join(REPO, PAGES, section, slug, "img", name)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    return "img/" + name


def url_of(section, slug):
    return f"{SITE}#{section}/{slug}"


# ---- commands ----
def cmd_add(a):
    ensure_repo()
    section = slugify(a.section)
    slug = slugify(a.slug or a.title)
    if os.path.exists(ppath(section, slug)):
        die(f"{section}/{slug} exists; use `edit`")
    if section not in {s["id"] for s in load_sections()}:
        die(f"section '{section}' is not in pages/sections.json; add it first: book.py section {section} \"Title\"")
    body = read_body(a.body) or ""
    meta = {"title": a.title, "added": today(), "updated": today()}
    if a.summary: meta["summary"] = a.summary
    if a.order is not None: meta["order"] = str(a.order)
    if a.image:
        meta["image"] = put_image(section, slug, a.image)
        if a.caption: meta["caption"] = a.caption
        if a.alt: meta["alt"] = a.alt
    check_meta(meta)
    os.makedirs(pdir(section, slug), exist_ok=True)
    with open(ppath(section, slug), "w", encoding="utf-8") as f:
        f.write(join_fm(meta, body))
    build_index()
    publish(f"page: {section}/{slug} — {a.title}", a.no_push)
    print(url_of(section, slug))


def cmd_edit(a):
    ensure_repo()
    section, slug = parse_id(a.id)
    path = ppath(section, slug)
    if not os.path.exists(path):
        die(f"{a.id} not found")
    with open(path, encoding="utf-8") as f:
        meta, body = split_fm(f.read())
    new_body = read_body(a.body)
    if new_body is not None: body = new_body
    if a.title: meta["title"] = a.title
    if a.summary is not None: meta["summary"] = a.summary
    if a.order is not None: meta["order"] = str(a.order)
    if a.caption is not None: meta["caption"] = a.caption
    if a.alt is not None: meta["alt"] = a.alt
    meta.setdefault("added", today())
    meta["updated"] = today()
    target = slugify(a.section) if a.section else section
    if target != section:
        if target not in {s["id"] for s in load_sections()}:
            die(f"section '{target}' is not in pages/sections.json")
        if os.path.exists(ppath(target, slug)):
            die(f"{target}/{slug} already exists")
        os.makedirs(pdir(target, slug), exist_ok=True)
        git("mv", path, ppath(target, slug))
        if os.path.isdir(os.path.join(REPO, PAGES, section, slug)):
            git("mv", os.path.join(REPO, PAGES, section, slug), os.path.join(REPO, PAGES, target, slug))
        section, path = target, ppath(target, slug)
    if a.image:
        meta["image"] = put_image(section, slug, a.image)
    check_meta(meta)
    with open(path, "w", encoding="utf-8") as f:
        f.write(join_fm(meta, body))
    build_index()
    publish(f"page: {section}/{slug} updated", a.no_push)
    print(url_of(section, slug))


def cmd_remove(a):
    ensure_repo()
    section, slug = parse_id(a.id)
    path = ppath(section, slug)
    if not os.path.exists(path):
        die(f"{a.id} not found")
    os.remove(path)
    assets = os.path.join(REPO, PAGES, section, slug)
    if os.path.isdir(assets):
        shutil.rmtree(assets)
    build_index()
    publish(f"page: {section}/{slug} removed", a.no_push)
    print(f"removed {section}/{slug}")


def cmd_section(a):
    ensure_repo()
    sections = load_sections()
    sid = slugify(a.id)
    for s in sections:
        if s["id"] == sid:
            s["title"] = a.title
            break
    else:
        sections.append({"id": sid, "title": a.title})
    save_sections(sections)
    build_index()
    publish(f"section: {sid} — {a.title}", a.no_push)


def cmd_list(a):
    ensure_repo()
    index = build_index()
    git("checkout", "-q", "--", os.path.join(PAGES, "index.json"))   # listing publishes nothing
    for s in index["sections"]:
        print(f"{s['id']}  {s['title']}")
        for p in s["pages"]:
            print(f"  {p['id']:<40} {p.get('added','')}  {p['title']}")
    print(SITE)


def cmd_reset(a):
    """Discard uncommitted changes in the clone (after a refused run) and come back to the published state."""
    if not os.path.isdir(os.path.join(REPO, ".git")):
        die(f"no clone at {REPO}")
    git("checkout", "-q", "--", ".")
    git("clean", "-qfd", "--", PAGES)
    print(f"book: {REPO} is back at {git('rev-parse', '--short', 'HEAD')}; " + ("clean" if not git("status", "--porcelain") else "still dirty outside pages/: " + git("status", "--porcelain")))


def cmd_index(a):
    # a local rebuild: no pull, no clean-tree demand, so it also serves the repo's own checkout and the tests
    build_index()
    print("pages/index.json rebuilt (not committed)")


def parse_id(i):
    parts = i.strip("/").split("/")
    if len(parts) != 2:
        die("page id is section/slug, e.g. organs/the-kidney")
    return parts[0], parts[1]


def main():
    ap = argparse.ArgumentParser(description="Goose TCM Library posting tool (content only).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--no-push", action="store_true", help="commit in the clone, do not push")

    p = sub.add_parser("add"); common(p)
    p.add_argument("--section", required=True); p.add_argument("--title", required=True); p.add_argument("--slug")
    p.add_argument("--body", help="Markdown file, or - for stdin"); p.add_argument("--image"); p.add_argument("--caption")
    p.add_argument("--alt"); p.add_argument("--summary"); p.add_argument("--order", type=int)
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("edit"); common(p)
    p.add_argument("id"); p.add_argument("--title"); p.add_argument("--body"); p.add_argument("--image"); p.add_argument("--caption")
    p.add_argument("--alt"); p.add_argument("--summary"); p.add_argument("--order", type=int); p.add_argument("--section")
    p.set_defaults(fn=cmd_edit)

    p = sub.add_parser("remove"); common(p); p.add_argument("id"); p.set_defaults(fn=cmd_remove)
    p = sub.add_parser("section"); common(p); p.add_argument("id"); p.add_argument("title"); p.set_defaults(fn=cmd_section)
    p = sub.add_parser("list"); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("index"); p.set_defaults(fn=cmd_index)
    p = sub.add_parser("reset"); p.set_defaults(fn=cmd_reset)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()

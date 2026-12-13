"""
Publish button for the admin server.

Saves in the admin write files in the working copy and nothing else. This module
lets you see those unpublished changes and publish them as ONE commit pushed to
the deploy branch, so a batch of edits makes one site rebuild instead of many.

Only paths the admin writes are ever committed (PUBLISH_PATHS). Anything else
that is modified in the working copy (e.g. a Gemfile.lock touched by the
codespace's own setup) is left alone and never published from here.

Endpoints (registered on the Flask app by register(app, repo_root)):
  GET  /api/publish/status   unpublished changes, commits not yet pushed, and
                             whether GitHub has commits this copy lacks
  POST /api/publish          commit the changes, rebase onto GitHub, push
  POST /api/publish/pull     fast-forward to GitHub when nothing is unpublished

The page widget (PUBLISH_WIDGET) is injected into every admin HTML page.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request

REMOTE = "origin"
BRANCH = os.getenv("ADMIN_PUBLISH_BRANCH", "master")

# Everything the admin server writes lives under one of these.
PUBLISH_PATHS = (
    "_data/",
    "_news/",
    "_posts/",
    "_projects/",
    "_books/",
    "_bibliography/",
    "_pages/",
    "_config.yml",
    "assets/",
)

# For the default commit message: first matching prefix wins.
AREAS = (
    ("_data/feelings.json", "photos"),
    ("_data/albumsilike.csv", "albums"),
    ("assets/img/albums I like/", "albums"),
    ("_news/", "news"),
    ("_posts/", "blog"),
    ("_projects/", "projects"),
    ("_books/", "books"),
    ("assets/img/book_covers/", "books"),
    ("_bibliography/", "publications"),
    ("assets/img/publication_preview/", "publications"),
    ("assets/pdf/", "publications"),
    ("_config.yml", "settings"),
    ("_data/socials.yml", "settings"),
    ("_pages/", "settings"),
    ("assets/img/prof_pic", "settings"),
)

FETCH_EVERY_S = 60
GIT_TIMEOUT_S = 60


class GitError(RuntimeError):
    def __init__(self, args: list[str], proc: subprocess.CompletedProcess):
        self.proc = proc
        out = (proc.stderr or proc.stdout or "").strip()
        super().__init__(f"git {' '.join(args)} failed: {out}")


def is_publishable(path: str) -> bool:
    return any(path == p or path.startswith(p) for p in PUBLISH_PATHS)


def area_of(path: str) -> str:
    for prefix, area in AREAS:
        if path.startswith(prefix):
            return area
    return "other"


def parse_porcelain_z(out: str) -> list[dict]:
    """Parse `git status --porcelain=v1 -z --no-renames`.

    With --no-renames every record is "XY <path>" (no second path), so splitting
    on NUL is exact even for paths with spaces or quotes.
    """
    changes = []
    for rec in out.split("\0"):
        if not rec:
            continue
        xy, path = rec[:2], rec[3:]
        if "?" in xy or "A" in xy:
            kind = "added"
        elif "D" in xy:
            kind = "deleted"
        else:
            kind = "modified"
        changes.append({"path": path, "kind": kind, "area": area_of(path)})
    return changes


def default_message(changes: list[dict]) -> str:
    areas = sorted({c["area"] for c in changes})
    if not areas:
        return "Admin: update site"
    return "Admin: update " + ", ".join(areas)


class Publisher:
    def __init__(self, repo_root: Path):
        self.root = Path(repo_root)
        self.lock = threading.Lock()
        self._last_fetch = 0.0
        self._fetch_error: str | None = None

    # -- git plumbing ---------------------------------------------------------

    def git(self, *args: str, input: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
        # --literal-pathspecs: file names such as "albums I like/[...].jpg" are
        # paths, not glob patterns.
        cmd = ["git", "--literal-pathspecs", *args]
        proc = subprocess.run(
            cmd, cwd=self.root, input=input, capture_output=True, text=True,
            timeout=GIT_TIMEOUT_S, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if check and proc.returncode != 0:
            raise GitError(list(args), proc)
        return proc

    def branch(self) -> str:
        return self.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    def fetch(self, force: bool = False) -> None:
        if not force and time.time() - self._last_fetch < FETCH_EVERY_S:
            return
        proc = self.git("fetch", "--quiet", REMOTE, BRANCH, check=False)
        self._last_fetch = time.time()
        self._fetch_error = None if proc.returncode == 0 else (proc.stderr.strip() or "git fetch failed")

    def ahead_behind(self) -> tuple[int, int]:
        upstream = f"{REMOTE}/{BRANCH}"
        if self.git("rev-parse", "--verify", "--quiet", upstream, check=False).returncode != 0:
            return 0, 0
        out = self.git("rev-list", "--left-right", "--count", f"HEAD...{upstream}").stdout.split()
        return int(out[0]), int(out[1])

    def all_changes(self) -> list[dict]:
        out = self.git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all").stdout
        return parse_porcelain_z(out)

    def in_progress_operation(self) -> str | None:
        gitdir = Path(self.git("rev-parse", "--absolute-git-dir").stdout.strip())
        for name, label in (("rebase-merge", "rebase"), ("rebase-apply", "rebase"),
                            ("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick")):
            if (gitdir / name).exists():
                return label
        return None

    def remote_web_url(self) -> str | None:
        url = self.git("remote", "get-url", REMOTE, check=False).stdout.strip()
        m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", url)
        return f"https://github.com/{m.group(1)}/{m.group(2)}" if m else None

    # -- operations -----------------------------------------------------------

    def status(self, fetch: bool = True, fresh: bool = False) -> dict:
        if fetch:
            self.fetch(force=fresh)
        changes = self.all_changes()
        publishable = [c for c in changes if is_publishable(c["path"])]
        ahead, behind = self.ahead_behind()
        branch = self.branch()
        web = self.remote_web_url()
        return {
            "branch": branch,
            "publish_branch": BRANCH,
            "on_publish_branch": branch == BRANCH,
            "changes": publishable,
            "count": len(publishable),
            "other_count": len(changes) - len(publishable),
            "ahead": ahead,
            "behind": behind,
            "busy": self.in_progress_operation(),
            "fetch_error": self._fetch_error,
            "default_message": default_message(publishable),
            "actions_url": f"{web}/actions" if web else None,
        }

    def publish(self, message: str | None) -> dict:
        branch = self.branch()
        if branch != BRANCH:
            raise PublishRefused(
                f"This copy is on branch '{branch}', not '{BRANCH}'. Publishing only works on "
                f"'{BRANCH}'. Create the codespace on '{BRANCH}'."
            )
        busy = self.in_progress_operation()
        if busy:
            raise PublishRefused(f"A git {busy} is in progress in this copy; finish or abort it in a terminal first.")

        changes = [c for c in self.all_changes() if is_publishable(c["path"])]
        committed = None
        if changes:
            spec = "\0".join(c["path"] for c in changes) + "\0"
            self.git("add", "--all", "--pathspec-from-file=-", "--pathspec-file-nul", input=spec)
            msg = (message or "").strip() or default_message(changes)
            # Passing the paths limits the commit to exactly these files, even
            # if something else was staged by hand.
            self.git("commit", "--quiet", "-m", msg, "--pathspec-from-file=-", "--pathspec-file-nul", input=spec)
            committed = self.git("rev-parse", "HEAD").stdout.strip()

        self.fetch(force=True)
        if self._fetch_error:
            raise PublishFailed(
                f"Could not reach GitHub: {self._fetch_error}. "
                + ("Your changes are committed in this copy; press Publish again to retry." if committed else "")
            )
        ahead, behind = self.ahead_behind()
        if ahead == 0:
            return {"ok": True, "nothing": True, "message": "Nothing to publish."}

        if behind:
            # GitHub has commits this copy lacks (e.g. an edit made elsewhere).
            # --autostash carries any non-published local edits across.
            proc = self.git("rebase", "--autostash", f"{REMOTE}/{BRANCH}", check=False)
            if proc.returncode != 0:
                self.git("rebase", "--abort", check=False)
                raise PublishConflict(
                    "GitHub has newer changes to the same files, so they could not be combined "
                    "automatically. Nothing was pushed, and your changes are safe in this copy as a "
                    "commit. In the codespace terminal, run `git pull --rebase`, resolve, then Publish again."
                )

        proc = self.git("push", "--quiet", REMOTE, f"HEAD:{BRANCH}", check=False)
        if proc.returncode != 0:
            raise PublishFailed(
                "Push to GitHub failed; your changes are committed in this copy, so press Publish "
                f"again to retry. Details: {(proc.stderr or proc.stdout).strip()}"
            )
        self.fetch(force=True)
        return {
            "ok": True,
            "sha": self.git("rev-parse", "HEAD").stdout.strip(),
            "files": len(changes),
            "commits": ahead,
            "actions_url": self.status(fetch=False)["actions_url"],
        }

    def pull(self) -> dict:
        """Fast-forward to GitHub. Only when nothing here is unpublished."""
        if self.branch() != BRANCH:
            raise PublishRefused(f"This copy is not on '{BRANCH}'.")
        self.fetch(force=True)
        if self._fetch_error:
            raise PublishFailed(f"Could not reach GitHub: {self._fetch_error}")
        st = self.status(fetch=False)
        if st["count"] or st["ahead"]:
            raise PublishRefused("You have unpublished changes; Publish brings in GitHub's changes too.")
        if not st["behind"]:
            return {"ok": True, "pulled": 0}
        # --autostash covers non-published local edits; --ff-only never merges.
        proc = self.git("pull", "--ff-only", "--autostash", "--quiet", REMOTE, BRANCH, check=False)
        if proc.returncode != 0:
            raise PublishFailed(f"Could not update from GitHub: {(proc.stderr or proc.stdout).strip()}")
        return {"ok": True, "pulled": st["behind"]}

    def sync_on_start(self) -> str:
        """At server start, fast-forward if this copy is clean and behind.

        A codespace can sit stopped for weeks while the site is edited elsewhere;
        this keeps the admin from showing (and later re-publishing over) stale data.
        """
        try:
            if self.branch() != BRANCH or self.in_progress_operation():
                return "skipped (not on publish branch or git busy)"
            result = self.pull()
            return f"pulled {result['pulled']} commit(s) from GitHub" if result.get("pulled") else "up to date"
        except (PublishError, GitError, subprocess.TimeoutExpired) as e:
            return f"skipped ({e})"


class PublishError(RuntimeError):
    status = 500


class PublishRefused(PublishError):
    status = 409


class PublishConflict(PublishError):
    status = 409


class PublishFailed(PublishError):
    status = 502


def register(app: Flask, repo_root: Path) -> Publisher:
    pub = Publisher(repo_root)

    def err(e: Exception, status: int):
        return jsonify({"ok": False, "error": str(e)}), status

    @app.route("/api/publish/status", methods=["GET"])
    def publish_status():
        try:
            return jsonify(pub.status(fresh=request.args.get("fresh") == "1"))
        except (GitError, subprocess.TimeoutExpired) as e:
            return err(e, 500)

    @app.route("/api/publish", methods=["POST"])
    def publish_now():
        if not pub.lock.acquire(blocking=False):
            return err(RuntimeError("A publish is already running."), 409)
        try:
            body = request.get_json(silent=True) or {}
            return jsonify(pub.publish(body.get("message")))
        except PublishError as e:
            return err(e, e.status)
        except (GitError, subprocess.TimeoutExpired) as e:
            return err(e, 500)
        finally:
            pub.lock.release()

    @app.route("/api/publish/pull", methods=["POST"])
    def publish_pull():
        if not pub.lock.acquire(blocking=False):
            return err(RuntimeError("A publish is already running."), 409)
        try:
            return jsonify(pub.pull())
        except PublishError as e:
            return err(e, e.status)
        except (GitError, subprocess.TimeoutExpired) as e:
            return err(e, 500)
        finally:
            pub.lock.release()

    @app.after_request
    def inject_widget(resp):
        if resp.mimetype == "text/html" and not resp.direct_passthrough:
            html = resp.get_data(as_text=True)
            if "</body>" in html and "id=\"publish-widget\"" not in html:
                i = html.rfind("</body>")
                resp.set_data(html[:i] + PUBLISH_WIDGET + html[i:])
        return resp

    return pub


# ---------------------------------------------------------------------------
# Page widget: a Publish button in the header plus a panel. Self-contained;
# uses each page's CSS variables where they exist.
# ---------------------------------------------------------------------------

PUBLISH_WIDGET = r"""
<div id="publish-widget"></div>
<style>
  #pub-btn { border: 1px solid var(--border, #2a2a2a); border-radius: 6px; padding: 6px 12px; font-size: 0.82rem;
    font-weight: 600; cursor: pointer; white-space: nowrap; background: transparent; color: var(--text-muted, #888);
    min-height: 32px; }
  #pub-btn.has-changes { background: var(--accent, #f3931e); color: #000; border-color: var(--accent, #f3931e); }
  #pub-btn.warn { color: var(--error, #e05252); border-color: var(--error, #e05252); }
  #pub-overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.55); z-index: 1000;
    align-items: flex-start; justify-content: center; padding: 6vh 12px; overflow-y: auto; }
  #pub-overlay.open { display: flex; }
  #pub-panel { width: 100%; max-width: 560px; background: var(--bg-raised, var(--bg-panel, #1a1a1a));
    color: var(--text, #e0e0e0); border: 1px solid var(--border, #2a2a2a); border-radius: 12px; padding: 20px;
    font-size: 0.9rem; line-height: 1.45; }
  #pub-panel h2 { font-size: 1.05rem; margin: 0 0 12px; color: var(--text-strong, #fff); }
  #pub-panel .pub-note { color: var(--text-muted, #888); font-size: 0.82rem; margin: 8px 0; }
  #pub-panel .pub-warn { color: var(--error, #e05252); margin: 8px 0; }
  #pub-panel .pub-ok { color: var(--success, #1DB954); margin: 8px 0; }
  #pub-panel ul { list-style: none; margin: 8px 0; padding: 0; max-height: 40vh; overflow-y: auto;
    border: 1px solid var(--border, #2a2a2a); border-radius: 8px; }
  #pub-panel li { padding: 6px 10px; border-bottom: 1px solid var(--border, #2a2a2a); font-size: 0.8rem;
    word-break: break-all; }
  #pub-panel li:last-child { border-bottom: none; }
  #pub-panel li .k { display: inline-block; min-width: 64px; color: var(--text-muted, #888); }
  #pub-panel input[type=text] { width: 100%; box-sizing: border-box; background: var(--input-bg, #0f0f0f);
    color: var(--text, #e0e0e0); border: 1px solid var(--border, #2a2a2a); border-radius: 8px; padding: 10px;
    font-size: 16px; /* 16px stops iOS Safari zooming in on focus */ }
  #pub-panel .pub-actions { display: flex; gap: 8px; justify-content: flex-end; margin-top: 14px; flex-wrap: wrap; }
  #pub-panel button { border-radius: 8px; padding: 10px 16px; font-size: 0.9rem; font-weight: 600; cursor: pointer;
    min-height: 44px; border: 1px solid var(--border, #2a2a2a); background: transparent; color: var(--text, #e0e0e0); }
  #pub-panel button.primary { background: var(--accent, #f3931e); color: #000; border-color: var(--accent, #f3931e); }
  #pub-panel button:disabled { opacity: 0.45; cursor: not-allowed; }
  #pub-panel a { color: var(--accent, #f3931e); }
</style>
<script>
(function () {
  const AREA_LABEL = {photos: 'Photos', albums: 'Albums', news: 'News', blog: 'Blog', projects: 'Projects',
    books: 'Books', publications: 'Publications', settings: 'Settings', other: 'Other'};
  let st = null, busy = false, result = null, loading = false;
  const origFetch = window.fetch.bind(window);

  const btn = document.createElement('button');
  btn.id = 'pub-btn'; btn.type = 'button'; btn.textContent = 'Publish';
  btn.addEventListener('click', openPanel);
  const header = document.querySelector('header');
  const theme = document.getElementById('theme-btn');
  if (header && theme && theme.parentNode === header) header.insertBefore(btn, theme);
  else if (header) header.appendChild(btn);
  else { btn.style.cssText = 'position:fixed;top:10px;right:10px;z-index:999'; document.body.appendChild(btn); }

  const overlay = document.createElement('div');
  overlay.id = 'pub-overlay';
  overlay.innerHTML = '<div id="pub-panel" role="dialog" aria-modal="true" aria-labelledby="pub-title"></div>';
  overlay.addEventListener('click', e => { if (e.target === overlay && !busy) closePanel(); });
  document.getElementById('publish-widget').appendChild(overlay);
  const panel = overlay.firstChild;

  function esc(s) { const d = document.createElement('div'); d.textContent = String(s); return d.innerHTML; }

  async function refresh(fresh) {
    try {
      const r = await origFetch('/api/publish/status' + (fresh ? '?fresh=1' : ''));
      st = await r.json();
      if (!r.ok) throw new Error(st.error || r.statusText);
    } catch (e) { st = {error: String(e.message || e)}; }
    renderButton();
    if (overlay.classList.contains('open') && !busy) renderPanel();
  }

  function renderButton() {
    btn.className = '';
    if (!st || st.error) { btn.textContent = 'Publish ?'; btn.classList.add('warn'); return; }
    const n = st.count + (st.count ? 0 : st.ahead);
    if (!st.on_publish_branch) { btn.textContent = 'Publish: wrong branch'; btn.classList.add('warn'); }
    else if (st.count) { btn.textContent = 'Publish · ' + st.count; btn.classList.add('has-changes'); }
    else if (st.ahead) { btn.textContent = 'Publish · not pushed'; btn.classList.add('has-changes'); }
    else if (st.behind) { btn.textContent = 'Update available'; }
    else { btn.textContent = 'Published ✓'; }
    btn.title = n ? n + ' unpublished change(s)' : 'Everything is published';
  }

  function renderPanel() {
    let h = '<h2 id="pub-title">Publish to the website</h2>';
    if (loading) {
      h += '<p class="pub-note">Checking for changes…</p><div class="pub-actions"><button type="button" data-a="close">Close</button></div>';
      panel.innerHTML = h; return wire();
    }
    if (result) h += result;
    if (!st || st.error) {
      h += '<p class="pub-warn">Could not read git status: ' + esc(st ? st.error : 'unknown') + '</p>';
      h += '<div class="pub-actions"><button type="button" data-a="close">Close</button></div>';
      panel.innerHTML = h; return wire();
    }
    if (!st.on_publish_branch) {
      h += '<p class="pub-warn">This copy is on branch <b>' + esc(st.branch) + '</b>. Publishing only works on <b>' +
        esc(st.publish_branch) + '</b>, so create the codespace on <b>' + esc(st.publish_branch) + '</b>.</p>';
    }
    if (st.busy) h += '<p class="pub-warn">A git ' + esc(st.busy) + ' is in progress; finish it in a terminal first.</p>';
    if (st.fetch_error) h += '<p class="pub-warn">Could not reach GitHub: ' + esc(st.fetch_error) + '</p>';

    const canPublish = st.on_publish_branch && !st.busy && (st.count || st.ahead);
    if (st.count) {
      const by = {};
      st.changes.forEach(c => { by[c.area] = (by[c.area] || 0) + 1; });
      h += '<p>' + st.count + ' unpublished change' + (st.count === 1 ? '' : 's') + ': ' +
        Object.keys(by).sort().map(a => esc(AREA_LABEL[a] || a) + ' (' + by[a] + ')').join(', ') + '</p>';
      h += '<ul>' + st.changes.map(c => '<li><span class="k">' + esc(c.kind) + '</span>' + esc(c.path) + '</li>').join('') + '</ul>';
      h += '<label class="pub-note" for="pub-msg">Description (optional)</label>' +
        '<input type="text" id="pub-msg" placeholder="' + esc(st.default_message) + '">';
      h += '<p class="pub-note">Unpublished changes live only in this codespace until you publish.</p>';
    } else if (st.ahead) {
      h += '<p>' + st.ahead + ' saved commit' + (st.ahead === 1 ? ' has' : 's have') + ' not reached GitHub yet (an earlier publish did not finish).</p>';
    } else if (!result) {
      h += '<p class="pub-ok">Everything is published.</p>';
    }
    if (st.behind && !st.count && !st.ahead) {
      h += '<p>GitHub has ' + st.behind + ' newer commit' + (st.behind === 1 ? '' : 's') + ' (edits made elsewhere). Get them before editing here.</p>';
    } else if (st.behind && canPublish) {
      h += '<p class="pub-note">GitHub has ' + st.behind + ' newer commit' + (st.behind === 1 ? '' : 's') + '; publishing combines them with yours.</p>';
    }
    if (canPublish) h += '<p class="pub-note">The site rebuilds after publishing; it takes a few minutes to go live.</p>';

    h += '<div class="pub-actions"><button type="button" data-a="close">Close</button>';
    if (st.behind && !st.count && !st.ahead && st.on_publish_branch) h += '<button type="button" class="primary" data-a="pull">Get latest</button>';
    if (canPublish) h += '<button type="button" class="primary" data-a="publish">Publish</button>';
    h += '</div>';
    panel.innerHTML = h; wire();
  }

  function wire() {
    panel.querySelectorAll('button[data-a]').forEach(b => b.addEventListener('click', () => {
      const a = b.dataset.a;
      if (a === 'close') closePanel(); else if (a === 'publish') doPublish(); else if (a === 'pull') doPull();
    }));
  }

  function setBusy(label) {
    busy = true;
    panel.querySelectorAll('button').forEach(b => { b.disabled = true; });
    const p = panel.querySelector('button[data-a=publish], button[data-a=pull]');
    if (p) p.textContent = label;
  }

  async function post(url, body) {
    const r = await origFetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
    let j = {}; try { j = await r.json(); } catch (e) {}
    if (!r.ok || !j.ok) throw new Error(j.error || ('HTTP ' + r.status));
    return j;
  }

  async function doPublish() {
    const msgEl = document.getElementById('pub-msg');
    const message = msgEl ? msgEl.value : '';
    setBusy('Publishing…');
    try {
      const j = await post('/api/publish', {message});
      if (j.nothing) result = '<p class="pub-ok">Nothing to publish.</p>';
      else result = '<p class="pub-ok">Published ✓ The site will update in a few minutes.' +
        (j.actions_url ? ' <a href="' + esc(j.actions_url) + '" target="_blank" rel="noopener">Watch the build</a>' : '') + '</p>';
    } catch (e) {
      result = '<p class="pub-warn">' + esc(e.message) + '</p>';
    }
    busy = false;
    await refresh();
    renderPanel();
  }

  async function doPull() {
    setBusy('Updating…');
    try {
      const j = await post('/api/publish/pull');
      result = '<p class="pub-ok">Updated from GitHub (' + j.pulled + ' commit' + (j.pulled === 1 ? '' : 's') + '). Reloading…</p>';
      renderPanel();
      setTimeout(() => location.reload(), 900);
      return;
    } catch (e) {
      result = '<p class="pub-warn">' + esc(e.message) + '</p>';
    }
    busy = false;
    await refresh();
    renderPanel();
  }

  async function openPanel() {
    result = null; loading = true; overlay.classList.add('open'); renderPanel();
    await refresh(true);
    loading = false;
    if (overlay.classList.contains('open') && !busy) renderPanel();
  }
  function closePanel() { overlay.classList.remove('open'); result = null; }
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !busy && overlay.classList.contains('open')) closePanel(); });

  // Recount after anything the page saves.
  let pending = null;
  window.fetch = function (input, init) {
    const p = origFetch(input, init);
    const method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (method !== 'GET' && url.indexOf('/api/') !== -1 && url.indexOf('/api/publish') === -1) {
      p.finally(() => { clearTimeout(pending); pending = setTimeout(refresh, 400); });
    }
    return p;
  };

  refresh();
  setInterval(() => { if (!document.hidden && !busy) refresh(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !busy) refresh(); });
})();
</script>
"""

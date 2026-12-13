# Site scripts

Python tooling for editing the site's content. Everything here writes to files in the repo
(`_data/`, `_news/`, `_posts/`, `_projects/`, `_books/`, `_bibliography/`, `assets/`). Nothing goes
live until it is pushed to `master`, which triggers the deploy workflow that rebuilds `gh-pages`. The
admin's **Publish** button does that push for you, as one commit (on your Mac too, when the repo is on
`master`).

The environment is managed by [pixi](https://pixi.sh) (`pixi.toml` and `pixi.lock` at the repo root).

## Run it locally (Mac)

```bash
brew install pixi            # once
cp .env.example .env         # once, then fill in the values
pixi run admin               # http://localhost:5001
```

Other tasks: `pixi run album-covers`, `pixi run album-years`, `pixi run cloudinary-usage`
(`pixi task list` shows them all). For one-off scripts, `pixi run python scripts/<name>.py`, or
`pixi shell` and then plain `python`.

## Run it in GitHub Codespaces (works from an iPad)

### Once

1. Add the five secrets from `.env.example` as Codespaces secrets for this repository at
   <https://github.com/settings/codespaces>.
2. On GitHub: **Code → Codespaces → Create codespace on master**. It must be `master`: the
   Publish button only publishes from `master`. The first build takes a few minutes.

Keep a single codespace. Each one has its own copy of the site, and unpublished changes live only
in the copy where you made them.

### Each time

1. Open <https://github.com/codespaces> and open the codespace. It starts in a minute or so.
2. The admin server starts on its own (`.devcontainer/start-admin.sh`). A message offers to open
   port 5001; tap it. If you miss it: **Ports** tab, row "Admin", globe icon. The admin's address
   stays the same for the life of the codespace, so you can bookmark it. The codespace has to be
   running for the bookmark to load.
3. Edit. Saves are written to the codespace's copy of the site, and the **Publish** button in
   the header counts them.
4. Tap **Publish** when you're done. It lists the changed files, then makes one commit, pushes it
   to `master`, and the deploy workflow rebuilds the site (a few minutes). If someone (you, on
   your laptop) pushed to `master` in the meantime, Publish combines both; if the same lines
   were changed in both places it stops, pushes nothing, and tells you.

Photo uploads go to Cloudinary right away. Only the page listing them waits for Publish.

The port is **Private** (the default): only your GitHub account can open it, which is the
admin's login. Never make it Public; the admin has no login of its own.

### Things to know

- A codespace stops after 30 minutes of inactivity and is deleted after 30 days unused (GitHub's
  defaults; both can be changed at <https://github.com/settings/codespaces>). Stopping keeps your
  unpublished changes; deletion loses them. Publish before you leave it for a while.
- When the codespace starts, the admin pulls in anything pushed to `master` elsewhere, if you
  have nothing unpublished. While it runs, the button shows **Update available** when GitHub has
  newer changes; open it and tap **Get latest**.
- Only files the admin writes are published: `_data/`, `_news/`, `_posts/`, `_projects/`,
  `_books/`, `_bibliography/`, `_pages/`, `_config.yml` and `assets/`. Anything else changed in
  the codespace (e.g. `Gemfile.lock`) is left alone; commit it yourself if you mean to.
- If the admin page won't open in Safari, check that Safari isn't blocking pop-ups for
  github.dev, and try reloading the page after signing in to GitHub.
- The Jekyll preview of the site runs on port 8080 (Ports tab, "Jekyll site preview").

## Secrets

`.env` (repo root, git-ignored) holds the credentials; see `.env.example` for the names. In
Codespaces they come from Codespaces secrets as environment variables instead.

- **Spotify**: album lookups, covers and years (<https://developer.spotify.com/dashboard>)
- **Cloudinary**: photo uploads for the Feelings page; see `CLOUDINARY.md`

Never commit real values.

## Scripts

| Script | What it does |
| --- | --- |
| `admin_server.py` | Flask admin UI for albums, photos, news, posts, projects, books, publications and site settings |
| `admin_publish.py` | The admin's Publish button: lists unpublished changes, commits them as one commit and pushes to `master` |
| `download_album_covers.py` | Downloads missing covers for `_data/albumsilike.csv` into `assets/img/albums I like/` |
| `add_album_years.py` | Fills in release years in `_data/albumsilike.csv` |
| `cloudinary_*.py` | Cloudinary maintenance (signed URLs, delivery checks, usage reports); see `CLOUDINARY.md` |

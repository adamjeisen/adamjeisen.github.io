# Site scripts

Python tooling for editing the site's content. Everything here writes to files in the repo
(`_data/`, `_news/`, `_posts/`, `_projects/`, `_books/`, `_bibliography/`, `assets/`). Nothing goes
live until you commit and push to `master`, which triggers the deploy workflow that rebuilds `gh-pages`.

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

## Run it in GitHub Codespaces

1. Add the five secrets from `.env.example` as Codespaces secrets for this repository at
   <https://github.com/settings/codespaces>. You only do this once.
2. On GitHub: **Code → Codespaces → Create codespace on master**. The first build takes a few
   minutes. It installs pixi and the environment (`.devcontainer/post-create.sh`) and starts Jekyll on
   port 8080.
3. In the codespace terminal: `pixi run admin`. Port 5001 opens in your browser. Keep the port's
   visibility **Private** (the default); the admin server has no login of its own.
4. Commit and push your changes from the codespace (Source Control panel or `git` in the terminal).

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
| `download_album_covers.py` | Downloads missing covers for `_data/albumsilike.csv` into `assets/img/albums I like/` |
| `add_album_years.py` | Fills in release years in `_data/albumsilike.csv` |
| `cloudinary_*.py` | Cloudinary maintenance (signed URLs, delivery checks, usage reports); see `CLOUDINARY.md` |

#!/usr/bin/env python3
"""Convert the /feelings/ photos from Cloudinary's `upload` type to `private`.

Why (scripts/CLOUDINARY.md section 6): the originals carry the phone's GPS EXIF, and
`upload` originals are downloadable by anyone with the URL. A `private` original needs a
signed URL; the derived thumbnails/lightbox images stay deliverable (they carry no
metadata), and existing derived images move with the asset (verified on one photo,
2026-12-14), so nothing has to be regenerated.

    python scripts/cloudinary_make_private.py --dry-run        # list what would change
    python scripts/cloudinary_make_private.py --limit 5        # convert 5 photos
    python scripts/cloudinary_make_private.py                  # convert everything left
    python scripts/cloudinary_make_private.py --revert         # private -> upload again

For each photo still of the source type, this calls the Upload API's `rename` with the
same public ID and `to_type`, with `invalidate=True` (purges the CDN copies of the old
URLs), then rewrites the photo's `url` to the canonical URL of the new type and re-signs
`thumb_url` / `large_url`. Progress is saved to _data/feelings.json every 25 photos and
at the end, so an interrupted run can simply be re-run. Every rename is appended to the
log file (JSON lines; git-ignored by default name), which is enough to audit or revert.

Credentials come from the environment (CLOUDINARY_URL etc.), as for the other scripts.
After a full run: `cloudinary_sign_urls.py --check` must pass, then commit and deploy
_data/feelings.json. Until that deploy, converted photos are broken on the live site.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from cloudinary_common import (
    REPO_ROOT,
    canonical_original_url,
    configure_cloudinary,
    feelings_image_config,
    iter_photos,
    parse_original_url,
    read_feelings,
    signed_photo_urls,
    write_feelings,
)

SAVE_EVERY = 25


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--revert", action="store_true", help="convert private -> upload instead")
    ap.add_argument("--limit", type=int, default=0, help="convert at most N photos (0 = all)")
    ap.add_argument("--dry-run", action="store_true", help="only list what would change")
    ap.add_argument("--workers", type=int, default=8, help="parallel rename calls (default 8)")
    ap.add_argument("--log", default=str(REPO_ROOT / "cloudinary_private_log.jsonl"))
    args = ap.parse_args()

    src, dst = ("private", "upload") if args.revert else ("upload", "private")
    fi = feelings_image_config()
    data = read_feelings()
    photos = [p for _, _, p in iter_photos(data)]

    # Two photo entries pointing at one asset would be renamed once and then "not found".
    ids = [parse_original_url(p["url"])["public_id"] for p in photos]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        sys.exit(f"Refusing to run: public IDs used by more than one photo: {sorted(dupes)[:5]}")

    todo = [p for p in photos if parse_original_url(p["url"])["type"] == src]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(photos)} photos; {len(todo)} to convert {src} -> {dst}"
          f"{' (dry run)' if args.dry_run else ''}.")
    if args.dry_run:
        for p in todo[:10]:
            print("  ", p["url"], "->", canonical_original_url(p["url"], dst))
        return
    if not todo:
        return

    cloudinary = configure_cloudinary()
    import cloudinary.api
    import cloudinary.exceptions
    import cloudinary.uploader

    def convert(pid: str) -> str:
        """One rename (runs in a worker thread; touches no shared state). Returns a status."""
        try:
            cloudinary.uploader.rename(pid, pid, type=src, to_type=dst, invalidate=True,
                                       resource_type="image")
            return "renamed"
        except cloudinary.exceptions.NotFound:
            # Already converted earlier (e.g. the one-photo test, or a rename whose response
            # was lost)? Confirm before trusting it.
            try:
                cloudinary.api.resource(pid, type=dst, resource_type="image")
                return f"already {dst}"
            except cloudinary.exceptions.NotFound:
                return "FAILED: not found as either type"
        except Exception as e:  # noqa: BLE001 - recorded and retried on the next run
            return f"FAILED: {type(e).__name__}: {e}"

    done = failed = 0
    log = open(args.log, "a", encoding="utf-8")
    t0 = time.time()
    by_pid = {parse_original_url(p["url"])["public_id"]: p for p in todo}
    pool = ThreadPoolExecutor(max_workers=args.workers)
    try:
        futures = {pool.submit(convert, pid): pid for pid in by_pid}
        # Results are applied here, in the main thread only, so feelings.json and the log
        # are never written concurrently.
        for i, fut in enumerate(as_completed(futures), 1):
            pid = futures[fut]
            p = by_pid[pid]
            status = fut.result()
            rec = {"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "public_id": pid, "from": src, "to": dst, "old_url": p["url"], "status": status}
            if status.startswith("FAILED"):
                failed += 1
                print(f"  {pid}: {status}", flush=True)
            else:
                p["url"] = canonical_original_url(p["url"], dst)
                p.update(signed_photo_urls(p["url"], fi))
                rec["new_url"] = p["url"]
                done += 1
            log.write(json.dumps(rec) + "\n")
            if i % SAVE_EVERY == 0:
                write_feelings(data)
                log.flush()
                rate = i / (time.time() - t0)
                print(f"  {i}/{len(todo)} ({rate:.1f}/s, ~{(len(todo) - i) / rate / 60:.0f} min left)",
                      flush=True)
    finally:
        # Always persist what was converted, even on an unexpected error or Ctrl-C.
        pool.shutdown(wait=False, cancel_futures=True)
        write_feelings(data)
        log.close()
    print(f"Converted {done}, failed {failed}, of {len(todo)}. Log: {Path(args.log)}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()

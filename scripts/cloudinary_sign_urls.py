#!/usr/bin/env python3
"""Store signed thumbnail + lightbox URLs for every /feelings/ photo.

Why: with Strict transformations on (and "Uploaded" restricted), Cloudinary only
*creates* derived images from signed URLs (or eager/API generation), so no
transformation needs to be allow-listed. The signature
is computed with the API secret, but the signature itself is not secret: it is
safe to commit and publish (it only authorises that exact transformation of that image).

    python scripts/cloudinary_sign_urls.py --check   # no credentials needed
    python scripts/cloudinary_sign_urls.py            # add/refresh thumb_url + large_url

Adds `thumb_url` and `large_url` to each photo in _data/feelings.json, using the
transformation strings in _config.yml (feelings_images). Re-run after changing those
strings. New uploads through scripts/admin_server.py are signed automatically.

--check exits non-zero if any photo (hidden ones included) has a missing signed URL,
one built from a transformation that no longer matches _config.yml, or one whose
delivery type (upload/private) differs from the photo's `url`. It also reports how many
photos are still `upload` type. It must pass before every deploy: an unsigned photo's
images can't be generated under Strict mode.
"""

from __future__ import annotations

import argparse
import sys

from cloudinary_common import (
    configure_cloudinary,
    delivery_type_of,
    feelings_image_config,
    iter_photos,
    parse_original_url,
    read_feelings,
    signed_photo_urls,
    transform_of,
    write_feelings,
)


def problems(data: list, fi: dict) -> list[str]:
    out = []
    want = {"thumb_url": fi["thumb_transform"], "large_url": fi["large_transform"]}
    for m, e, p in iter_photos(data):
        where = f"{m.get('id')}/{e.get('id')} {p.get('url')}"
        try:
            want_type = parse_original_url(p.get("url", ""))["type"]
        except ValueError as exc:
            out.append(f"{where}: {exc}")
            continue
        for key, t in want.items():
            got = transform_of(p.get(key, ""))
            if got != t:
                out.append(f"{where}: {key} "
                           f"{'missing/unsigned' if got is None else f'has {got!r}, want {t!r}'}")
            elif delivery_type_of(p[key]) != want_type:
                out.append(f"{where}: {key} is {delivery_type_of(p[key])!r} type, "
                           f"url is {want_type!r}; re-sign")
    return out


def type_counts(data: list) -> dict:
    counts: dict = {}
    for _, _, p in iter_photos(data):
        try:
            t = parse_original_url(p.get("url", ""))["type"]
        except ValueError:
            t = "unparseable"
        counts[t] = counts.get(t, 0) + 1
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only verify; no credentials needed")
    args = ap.parse_args()

    fi = feelings_image_config()
    data = read_feelings()
    n = sum(1 for _ in iter_photos(data))

    if args.check:
        bad = problems(data, fi)
        for b in bad[:20]:
            print(b)
        if bad:
            sys.exit(f"{len(bad)} problem(s) across {n} photos. Run without --check to (re)sign.")
        print(f"OK: all {n} photos have signed thumb_url/large_url matching _config.yml "
              f"and their delivery type. Types: {type_counts(data)}")
        return

    configure_cloudinary()
    changed = 0
    for _, _, p in iter_photos(data):
        new = signed_photo_urls(p["url"], fi)
        if any(p.get(k) != v for k, v in new.items()):
            p.update(new)
            changed += 1
    if changed:
        write_feelings(data)
    print(f"Signed URLs updated for {changed} of {n} photos.")
    bad = problems(data, fi)
    if bad:
        sys.exit(f"Unexpected: {len(bad)} problem(s) remain, e.g. {bad[0]}")


if __name__ == "__main__":
    main()

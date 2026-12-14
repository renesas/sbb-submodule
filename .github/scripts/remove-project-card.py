#!/usr/bin/env python3
"""Remove a project card by matching its GitHub Pages URL in projects.html.

Pass --submodule smooth-lighting to find the card linking to
https://renesas.github.io/smooth-lighting/ . No issue lookup is performed.
Default is preview; --apply writes projects.html.
"""
import argparse
import os
import html
import re
import sys
from pathlib import Path

CARD_RE = re.compile(r'(?m)^[ \t]*<article\b[^>]*>.*?</article>[ \t]*\n?', re.S | re.M)
LINK_RE = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>', re.I)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--submodule', required=True, help='Short name, e.g. smooth-lighting')
    ap.add_argument('--projects-html', type=Path, default=Path('projects.html'))
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    name = args.submodule.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name) or '..' in name:
        ap.error('Use only the short submodule name, e.g. smooth-lighting')
    # Match the exact final URL path component, not the display title.
    # This supports cards whose marketing name differs from the submodule name.
    url = f'https://{os.environ.get("SBB_GITHUB_OWNER", "renesas")}.github.io/{name}'.lower()

    page = args.projects_html.read_text(encoding='utf-8')
    matches = []
    for match in CARD_RE.finditer(page):
        card = match.group()
        # Require the exact generated card markers and text to avoid deleting
        # unrelated manually maintained project cards.
        if not re.search(r'<article\b[^>]*\bdata-project\b[^>]*\bdata-mcu=', card):
            continue
        if not re.search(r'<p>\s*View the application project documentation\.\s*</p>', card):
            continue
        if not re.search(r'>\s*Open documentation\s*</a>', card):
            continue
        links = [html.unescape(h).rstrip('/').lower() for h in LINK_RE.findall(card)]
        if url in links:
            matches.append(match)
    if len(matches) != 1:
        ap.error(f'Expected exactly one generated card for {url}; found {len(matches)}. No changes made.')
    match = matches[0]
    print(f'Submodule: {name}\nMatched documentation URL: {url}/')
    if not args.apply:
        print('DRY RUN: generated project card found; no file changed.')
        return
    updated = page[:match.start()] + page[match.end():]
    args.projects_html.write_text(updated, encoding='utf-8', newline='')
    print('Removed exactly one generated project card from projects.html.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        print(f'::error::{exc}', file=sys.stderr)
        sys.exit(1)

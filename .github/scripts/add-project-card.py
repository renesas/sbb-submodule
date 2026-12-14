#!/usr/bin/env python3
"""Add an Xplore project card to projects.html for an approved SBB submission.

Inputs
  --sbb-dir         Newly added submodule path (workflow verifies its creation),
                    e.g. software-building-blocks/smooth-lighting
  --issues          One or more JSON files: [{"number": 12, "body": "<issue form body>"}, ...]
                    The first issue whose "Xplore Submodule Directory" equals --sbb-dir wins.
  --submodule-url   (optional) The URL the submodule actually points at. Must match the
                    repository URL in the issue, so a PR can't be paired with the wrong issue.
  --projects-html   Page to update (default: projects.html)

Behaviour
  * data-mcu  <- ticked "Supported Boards", each emitted as "FPB-RAxxxx RAxxxx"
  * <h3>      <- "SBB Marketing Name" from the issue form
  * href      <- "GitHub.io Document URL" from the issue form
  * <p>       <- same boilerplate as the existing application-project cards
  * Only invoked for newly created submodules (verified against before/after commits).
  * Idempotent: if a card with the same documentation URL exists, nothing changes.
  * The file is patched as text (not re-serialised) so the PR diff is just the new card.

Everything that originates from an issue is treated as untrusted:
values are validated against strict patterns and HTML-escaped before being written.
"""
import argparse
import os
import html
import json
import re
import sys
from pathlib import Path

CARD_DESCRIPTION = "View the application project documentation."
CARD_LINK_TEXT = "Open documentation"

GITHUB_REPO_RE = re.compile(
    r"^(?:https://github\.com/|git@github\.com:)"
    r"(?P<owner>[A-Za-z0-9-]+)/(?P<repo>[A-Za-z0-9._-]+?)(?:\.git)?/?$"
)
# Documentation URL: https://<owner>.github.io/<repo>[/]  (nothing else, no query/fragment)
PAGES_URL_RE = re.compile(
    r"^https://(?P<owner>[A-Za-z0-9-]+)\.github\.io/(?P<repo>[A-Za-z0-9._-]+)/?$"
)
ALLOWED_OWNER = os.environ.get("SBB_GITHUB_OWNER", "renesas")  # SBB repos and their GitHub Pages must live in this org
MAX_NAME_LEN = 120
BOARD_RE = re.compile(r"^FPB-(RA[0-9A-Z]{3,5})$")
GRID_OPEN_RE = re.compile(r'<div\b[^>]*\bid="project-grid"[^>]*>')

# Issue-form field labels (must match sbb-submission.yml)
F_NAME = "SBB Repo Name"
F_REPO = "GitHub Repository URL"
F_LONGNAME = "SBB Marketing Name"
F_DOCURL = "GitHub.io Document URL"
F_DIR = "Xplore Submodule Directory"
F_BOARDS = "Supported Boards"


def fail(msg):
    print(f"::error::{msg}")
    sys.exit(1)


def warn(msg):
    print(f"::warning::{msg}")


def parse_form(body):
    """Issue forms render as '### Label\\n\\nvalue' blocks."""
    parts = re.split(r"(?m)^###[ \t]+(.+?)[ \t]*$", body.replace("\r\n", "\n"))
    fields = {}
    for i in range(1, len(parts) - 1, 2):
        value = parts[i + 1].strip()
        fields[parts[i].strip()] = "" if value == "_No response_" else value
    return fields


def norm_dir(path):
    return path.strip().strip("/")


def find_issue(issue_files, sbb_dir, issue_number):
    """Use the single issue explicitly linked to the merged PR, never directory search."""
    candidates = [issue for file in issue_files for issue in json.loads(Path(file).read_text())]
    matches = [issue for issue in candidates if issue.get("number") == issue_number]
    if len(matches) != 1:
        fail(f"Expected issue #{issue_number} exactly once; found {len(matches)}")
    issue = matches[0]
    labels = {label["name"] for label in issue.get("labels", [])}
    if "sbb-submission" not in labels:
        fail(f"Issue #{issue_number} is not an SBB submission")
    fields = parse_form(issue.get("body") or "")
    requested = norm_dir(fields.get(F_DIR, ""))
    if not requested:
        requested = f"software-building-blocks/{fields.get(F_NAME, '').strip()}"
    if requested != norm_dir(sbb_dir):
        fail(f"Issue #{issue_number} targets {requested}, not {sbb_dir}")
    return issue_number, fields


def parse_repo(url):
    m = GITHUB_REPO_RE.match(url.strip())
    return (m["owner"].lower(), m["repo"]) if m else None


def boards_from(field):
    """Return ['FPB-RA4E2', ...] for ticked boxes, de-duplicated, in form order."""
    boards = []
    for token in re.findall(r"(?mi)^\s*-\s*\[x\]\s*(\S+)", field):
        token = token.upper()
        if not BOARD_RE.match(token):
            fail(f"Unexpected board name in issue: {token!r}")
        if token not in boards:
            boards.append(token)
    return boards


def build_card(name, mcu, href):
    e = html.escape
    return (
        f'<article class="card" data-project data-mcu="{e(mcu)}">\n'
        f"    <h3>{e(name)}</h3>\n"
        f"    <p>{e(CARD_DESCRIPTION)}</p>\n"
        f'    <a class="button" href="{e(href)}" target="_blank" rel="noopener">\n'
        f"        {e(CARD_LINK_TEXT)}\n"
        f"    </a>\n"
        f"</article>\n"
    )


def insert_card(page, card, href):
    # Some existing hrefs omit the trailing slash; compare without it.
    existing = {h.rstrip("/") for h in re.findall(r'href="([^"]+)"', page)}
    if href.rstrip("/") in existing:
        return None

    grid = GRID_OPEN_RE.search(page)
    if not grid:
        fail('Could not find <div id="project-grid"> in the projects page.')
    close = page.find("</div>", grid.end())
    if close == -1 or "<div" in page[grid.end():close]:
        fail("project-grid contains nested <div>s; update add-project-card.py to match.")

    # Insert on its own lines just before the grid's closing </div>, indented like
    # the existing cards (5 spaces).
    line_start = page.rfind("\n", 0, close) + 1
    indented = "".join(f"     {line}\n" if line.strip() else "\n" for line in card.splitlines())
    return page[:line_start] + indented + page[line_start:]



def is_new_submodule(before, after, path):
    """Require a new gitlink and a newly registered .gitmodules path."""
    import subprocess

    def git(*args, check=True):
        result = subprocess.run(["git", *args], text=True, capture_output=True)
        if check and result.returncode:
            fail(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout if result.returncode == 0 else ""

    old = git("ls-tree", before, "--", path)
    new = git("ls-tree", after, "--", path)
    if old.strip() or not new.startswith("160000 commit "):
        return False

    def paths(rev):
        content = git("show", f"{rev}:.gitmodules", check=False)
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8") as tmp:
            tmp.write(content)
            tmp.flush()
            lines = git("config", "-f", tmp.name, "--get-regexp", r"^submodule\..*\.path$", check=False)
        return {line.split(None, 1)[1].strip() for line in lines.splitlines() if len(line.split(None, 1)) == 2}

    return path not in paths(before) and path in paths(after)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sbb-dir", required=True)
    ap.add_argument("--before-sha", required=True)
    ap.add_argument("--after-sha", required=True)
    ap.add_argument("--issues", nargs="+", required=True)
    ap.add_argument("--issue-number", type=int, required=True)
    ap.add_argument("--matched-issue-output")
    ap.add_argument("--submodule-url")
    ap.add_argument("--projects-html", default="projects.html")
    args = ap.parse_args()
    if not is_new_submodule(args.before_sha, args.after_sha, args.sbb_dir):
        print(f"Skipping {args.sbb_dir}: not a newly created submodule in this push.")
        return

    number, fields = find_issue(args.issues, args.sbb_dir, args.issue_number)
    if not fields:
        fail(
            f"No sbb-submission issue has 'Xplore Submodule Directory' = {args.sbb_dir}. "
            "Link the issue from the PR body (e.g. 'Closes #123') and make sure the "
            "directory in the issue matches the submodule path."
        )
    print(f"Using issue #{number} for {args.sbb_dir}")
    if args.matched_issue_output:
        Path(args.matched_issue_output).write_text(str(number) + "\n")

    repo = parse_repo(fields.get(F_REPO, ""))
    if not repo:
        fail(f"Issue #{number}: repository URL is not a valid github.com URL: {fields.get(F_REPO)!r}")
    if repo[0] != ALLOWED_OWNER:
        fail(f"Issue #{number}: repository must be in the '{ALLOWED_OWNER}' org (got {fields[F_REPO]}).")
    if args.submodule_url:
        actual = parse_repo(args.submodule_url)
        if actual is None or actual[0] != repo[0] or actual[1].lower() != repo[1].lower():
            fail(
                f"Issue #{number} says the repo is {fields[F_REPO]} but the submodule "
                f"{args.sbb_dir} points at {args.submodule_url}."
            )
    doc = PAGES_URL_RE.match(fields.get(F_DOCURL, "").strip())
    if not doc:
        fail(
            f"Issue #{number}: '{F_DOCURL}' must look like https://<owner>.github.io/<repo> "
            f"(got {fields.get(F_DOCURL)!r})."
        )
    if doc["owner"].lower() != ALLOWED_OWNER:
        fail(f"Issue #{number}: documentation URL must be https://{ALLOWED_OWNER}.github.io/<repo> (got {fields[F_DOCURL]!r}).")
    href = f"https://{ALLOWED_OWNER}.github.io/{doc['repo']}/"
    if doc["repo"].lower() != repo[1].lower():
        warn(f"Issue #{number}: documentation URL {href} does not match repository {fields[F_REPO]}.")

    boards = boards_from(fields.get(F_BOARDS, ""))
    if not boards:
        fail(f"Issue #{number}: no Supported Boards are ticked, so data-mcu would be empty.")
    mcu = " ".join(f"{b} {b[len('FPB-'):]}" for b in boards)

    name = " ".join(fields.get(F_LONGNAME, "").split())
    if not name:
        fail(f"Issue #{number}: '{F_LONGNAME}' is empty.")
    if len(name) > MAX_NAME_LEN:
        fail(f"Issue #{number}: '{F_LONGNAME}' is longer than {MAX_NAME_LEN} characters.")

    page_path = Path(args.projects_html)
    page = page_path.read_text(encoding="utf-8")
    updated = insert_card(page, build_card(name, mcu, href), href)
    if updated is None:
        print(f"Card for {href} already exists in {page_path}; nothing to do.")
        return
    page_path.write_text(updated, encoding="utf-8", newline="")
    print(f"Added card '{name}' ({mcu}) -> {href}")


if __name__ == "__main__":
    main()

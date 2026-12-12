#!/usr/bin/env bash
set -u
if [[ $# -ne 1 || ! -d "$1" ]]; then
  echo "Usage: $0 <existing-sbb-directory>" >&2
  exit 1
fi
SUBMODULE_DIR="${1%/}"
BASENAME="$(basename "$SUBMODULE_DIR")"
status=0
# Accept a prebuilt HTML landing page OR the standard Pages deployment workflow.
if ! find "$SUBMODULE_DIR" -type f -name index.html -print -quit | grep -q . &&
   [[ ! -f "$SUBMODULE_DIR/.github/workflows/build-deploy-doc-page.yml" ]]; then
  echo "$BASENAME is missing index.html and .github/workflows/build-deploy-doc-page.yml."
  status=1
fi
if [[ ! -s "$SUBMODULE_DIR/LICENSE" ]]; then
  echo "$BASENAME doesn't have a license file with text in it."
  status=1
fi
if [[ ! -d "$SUBMODULE_DIR/doc" && ! -d "$SUBMODULE_DIR/docs" ]]; then
  echo "$BASENAME doesn't have a doc or docs directory."
  status=1
fi
if [[ ! -d "$SUBMODULE_DIR/examples/vscode" ]] || [[ -z "$(ls -A "$SUBMODULE_DIR/examples/vscode" 2>/dev/null)" ]]; then
  echo "$BASENAME doesn't have an examples/vscode directory with files in it."
  status=1
elif ! find "$SUBMODULE_DIR/examples/vscode" -type f -name '*.hex' -print -quit | grep -q .; then
  echo "$BASENAME doesn't have hex files."
  status=1
fi
exit "$status"

#!/usr/bin/env bash
set -u

if [[ $# -ne 1 || ! -d "$1" ]]; then
  echo "Usage: $0 <existing-sbb-directory>" >&2
  exit 2
fi

SUBMODULE_DIR="${1%/}"
BASENAME="$(basename "$SUBMODULE_DIR")"
status=0

if ! find "$SUBMODULE_DIR" -type f -name index.html -print -quit | grep -q .; then
  echo "$BASENAME doesn't have an index.html file."
  status=1
fi
if [[ ! -s "$SUBMODULE_DIR/LICENSE" ]]; then
  echo "$BASENAME doesn't have a nonempty LICENSE file."
  status=1
fi
if [[ ! -d "$SUBMODULE_DIR/doc" && ! -d "$SUBMODULE_DIR/docs" ]]; then
  echo "$BASENAME doesn't have a doc or docs directory."
  status=1
fi
if [[ ! -d "$SUBMODULE_DIR/examples/vscode" ]] || [[ -z "$(ls -A "$SUBMODULE_DIR/examples/vscode" 2>/dev/null)" ]]; then
  echo "$BASENAME doesn't have a nonempty examples/vscode directory."
  status=1
elif ! find "$SUBMODULE_DIR/examples/vscode" -type f -name '*.hex' -print -quit | grep -q .; then
  echo "$BASENAME doesn't have any .hex files in examples/vscode."
  status=1
fi
exit "$status"


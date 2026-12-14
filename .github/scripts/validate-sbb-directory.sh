#!/usr/bin/env bash
# SBB structure checks. Each failed check is printed for the workflow summary.
set -uo pipefail
sbb="${1:?Usage: validate-sbb-directory.sh <sbb-directory>}"
name="$(basename "$sbb")"
fail=0
check_file() {
  local file="$1"
  if [[ -s "$sbb/$file" ]]; then
    echo "[PASS] $name: $file"
  else
    if [[ "$file" == LICENSE ]]; then
      echo "[FAIL] $name doesn't have a license file with text in it."
    else
      echo "[FAIL] $name: missing or empty $file"
    fi
    fail=1
  fi
}
check_dir() {
  local dir="$1"
  if [[ -d "$sbb/$dir" ]]; then
    echo "[PASS] $name: $dir/"
  else
    echo "[FAIL] $name: missing $dir/"
    fail=1
  fi
}
check_file LICENSE
check_file metadata.r365.xml
if [[ -d "$sbb/docs" ]]; then
  echo "[PASS] $name: docs/"
elif [[ -d "$sbb/doc" ]]; then
  echo "[PASS] $name: doc/"
else
  echo "[FAIL] $name: missing docs/ or doc/"
  fail=1
fi
check_dir src
check_dir examples/vscode
if find "$sbb" -type f -name index.html -print -quit | grep -q . ||
   [[ -f "$sbb/.github/workflows/build-deploy-github-page.yml" ]]; then
  echo "[PASS] $name: index.html or build-deploy-github-page.yml present"
else
  echo "[FAIL] $name: neither index.html nor .github/workflows/build-deploy-github-page.yml present"
  fail=1
fi
if [[ "$fail" -ne 0 ]]; then
  echo "[FAIL] $name: SBB validation failed"
  exit 1
fi
echo "[PASS] $name: SBB validation passed"

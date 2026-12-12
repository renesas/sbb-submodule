#!/usr/bin/env bash
# Xplore SBB update scanner: validate before PR; dry-run defaults to true.
# Immediate merge is allowed ONLY in renesas/sbb-submodule, for testing.
# Expected environment: REPO, BASE_BRANCH, SBB_FILTER, DRY_RUN, GH_TOKEN.
set -euo pipefail
export GIT_TERMINAL_PROMPT=0

repo="${REPO:-${GITHUB_REPOSITORY:-}}"
base="${BASE_BRANCH:-main}"
filter="${SBB_FILTER:-}"
dry="${DRY_RUN:-true}"

[[ -n "$repo" ]] || { echo '::error::REPO or GITHUB_REPOSITORY must be set'; exit 1; }
[[ "$dry" == true || "$dry" == false ]] || { echo "::error::Invalid DRY_RUN value: $dry"; exit 1; }
[[ -z "$filter" || "$filter" =~ ^[A-Za-z0-9._-]+$ ]] || { echo '::error::Invalid SBB_FILTER'; exit 1; }
[[ "$base" =~ ^[A-Za-z0-9._/-]+$ ]] || { echo '::error::Invalid BASE_BRANCH'; exit 1; }
[[ -f .gitmodules ]] || { echo '::error::.gitmodules not found'; exit 1; }
[[ -f .github/scripts/validate-sbb-directory.sh ]] || { echo '::error::SBB validator not found'; exit 1; }

if [[ "$dry" == true ]]; then
  echo '::notice::DRY RUN: no GitHub Issues, branches, pushes, PRs or merges will be created.'
else
  [[ -n "${GH_TOKEN:-}" ]] || { echo '::error::GH_TOKEN is required for write operations'; exit 1; }
  git config user.name 'github-actions[bot]'
  git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
  gh label create sbb-validation-failed -R "$repo" --color d73a4a \
    --description 'SBB update failed preliminary validation' --force >/dev/null
fi

report="$(mktemp)"
trap 'rm -f "$report"' EXIT
printf '| SBB | Status | Details |\n|---|---|---|\n' > "$report"
checked=0; unchanged=0; passed=0; failed=0; skipped=0; prs=0; merged=0

notify_failure() {
  local name="$1" old="$2" candidate="$3" detail="$4" title issue body
  [[ "$dry" == false ]] || return 0
  title="[SBB update validation failed] $name"
  body="SBB: $name
Current SHA: $old
Candidate SHA: $candidate
Validation: $detail
Workflow: https://github.com/$repo/actions/runs/${GITHUB_RUN_ID:-0}
The pinned Xplore commit was not changed."
  issue="$(gh issue list -R "$repo" --state open --limit 500 --json number,title \
    --jq ".[] | select(.title == \"$title\") | .number" | head -1)"
  if [[ -n "$issue" ]]; then
    gh issue comment "$issue" -R "$repo" --body "$body"
  else
    gh issue create -R "$repo" --title "$title" --body "$body" --label sbb-validation-failed
  fi
}

while IFS= read -r key; do
  section="${key%.path}"
  path="$(git config -f .gitmodules --get "$key")"
  [[ "$path" =~ ^software-building-blocks/[A-Za-z0-9._-]+$ ]] || continue
  name="${path#software-building-blocks/}"
  [[ -z "$filter" || "$filter" == "$name" ]] || continue
  old="$(git ls-files --stage -- "$path" | awk '$1=="160000" {print $2}')"
  [[ "$old" =~ ^[0-9a-f]{40}$ ]] || continue

  url="$(git config -f .gitmodules --get "${section}.url")"
  tracking="$(git config -f .gitmodules --get "${section}.branch" || true)"
  [[ -n "$tracking" && "$tracking" != '.' ]] || tracking=main
  if [[ ! "$url" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\.git)?$ ]] ||
     [[ ! "$tracking" =~ ^[A-Za-z0-9._/-]+$ ]]; then
    skipped=$((skipped+1))
    printf '| %s | SKIP | Unsupported URL or branch |\n' "$name" >> "$report"
    continue
  fi

  checked=$((checked+1))
  remote="$(timeout 40 git ls-remote "$url" "refs/heads/$tracking" 2>/dev/null | awk 'NR==1 {print $1}' || true)"
  if [[ "$remote" == "$old" ]]; then
    unchanged=$((unchanged+1))
    printf '| %s | UNCHANGED | %s |\n' "$name" "${old:0:12}" >> "$report"
    continue
  fi

  detail=''
  if [[ ! "$remote" =~ ^[0-9a-f]{40}$ ]]; then
    detail='Remote branch unavailable'
  else
    tmp="$(mktemp -d)"
    if timeout 240 git clone --quiet --depth 1 --branch "$tracking" "$url" "$tmp/repo" &&
       [[ "$(git -C "$tmp/repo" rev-parse HEAD)" == "$remote" ]] &&
       bash .github/scripts/validate-sbb-directory.sh "$tmp/repo" > "$tmp/log" 2>&1; then
      :
    else
      detail="$( (cat "$tmp/log" 2>/dev/null || true) | tr '\n' ';' | cut -c 1-300)"
      [[ -n "$detail" ]] || detail='Checkout failed or remote branch changed during scan'
    fi
    rm -rf "$tmp"
  fi

  if [[ -n "$detail" ]]; then
    failed=$((failed+1))
    printf '| %s | FAIL | %s |\n' "$name" "$detail" >> "$report"
    echo "::error::Validation failed for $name: $detail"
    notify_failure "$name" "$old" "${remote:-unavailable}" "$detail"
    continue
  fi

  passed=$((passed+1))
  printf '| %s | PASS | %s -> %s |\n' "$name" "${old:0:12}" "${remote:0:12}" >> "$report"

  # IMPORTANT: before ANY git switch, commit, push, PR creation, or merge.
  if [[ "$dry" == true ]]; then
    echo "[DRY RUN] PASS: $name ($old -> $remote)"
    echo '[DRY RUN] Would create update branch and PR; would not push or merge.'
    continue
  fi

  branch="automation/sbb-$name"
  existing="$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')"
  if [[ -n "$existing" ]]; then
    echo "Existing PR #$existing for $name; skipping duplicate."
    continue
  fi
  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    echo "::warning::Remote branch $branch exists; skipping to avoid overwrite."
    continue
  fi

  git switch --quiet -C "$branch" "origin/$base"
  git update-index --add --cacheinfo "160000,$remote,$path"
  git commit --quiet -m "Update SBB $name to ${remote:0:12}"
  git push --quiet origin "HEAD:refs/heads/$branch"
  pr_url="$(gh pr create -R "$repo" --base "$base" --head "$branch" \
    --title "Update SBB: $name" \
    --body "Automated existing-submodule update $path: $old -> $remote. Preliminary validation passed.")"
  prs=$((prs+1))
  echo "Created PR: $pr_url"

  # Second safeguard protects against future script refactoring.
  if [[ "$dry" == true ]]; then
    echo '[DRY RUN] Merge skipped.'
  elif [[ "$repo" == 'renesas/sbb-submodule' ]]; then
    # Testing only: immediate merge does NOT wait for separate PR checks.
    gh pr merge "$pr_url" -R "$repo" --squash --delete-branch
    merged=$((merged+1))
    echo "Merged test PR for $name"
  else
    echo "::notice::Manual PR merge required outside renesas/sbb-submodule."
  fi
  git switch --quiet "$base"
done < <(git config -f .gitmodules --name-only --get-regexp '^submodule\..*\.path$')

{
  echo '## SBB update scan'
  echo "Dry run: $dry | Checked: $checked | Unchanged: $unchanged | Passed: $passed | Failed: $failed | Skipped: $skipped | PRs: $prs | Merged: $merged"
  echo ''
  cat "$report"
} >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"

if (( failed > 0 )); then
  echo "::error::$failed SBB update(s) failed validation."
  exit 1
fi
exit 0

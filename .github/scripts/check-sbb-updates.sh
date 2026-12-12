#!/usr/bin/env bash
# Existing gitlinks only; never adds a new SBB. Manual PR merge required.
set -euo pipefail
export GIT_TERMINAL_PROMPT=0
repo="${REPO:?}"; base="${BASE_BRANCH:-main}"
filter="${SBB_FILTER:-}"; dry="${DRY_RUN:-false}"
[[ "$dry" == true || "$dry" == false ]] || { echo 'Invalid dry_run'; exit 1; }
[[ -z "$filter" || "$filter" =~ ^[A-Za-z0-9._-]+$ ]] || { echo 'Invalid SBB filter'; exit 1; }
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
summary="$(mktemp)"; printf '| SBB | Status | Detail |\n|---|---|---|\n' > "$summary"
checked=0; unchanged=0; passed=0; failed=0; prs=0; skipped=0
if [[ "$dry" == false ]]; then
  gh label create sbb-validation-failed -R "$repo" --color d73a4a --description 'Update validation failed' --force >/dev/null
fi
notify_failure() {
  local name="$1" old="$2" candidate="$3" detail="$4" title issue body
  title="[SBB update validation failed] $name"
  body="SBB: $name
Current SHA: $old
Candidate SHA: $candidate
Validation: $detail
Workflow: https://github.com/$repo/actions/runs/${GITHUB_RUN_ID:-0}
Xplore submodule remains unchanged."
  [[ "$dry" == false ]] || return 0
  issue="$(gh issue list -R "$repo" --state open --limit 500 --json number,title \
    --jq ".[] | select(.title == \"$title\") | .number" | head -1)"
  if [[ -n "$issue" ]]; then
    gh issue comment "$issue" -R "$repo" --body "$body"
  else
    gh issue create -R "$repo" --title "$title" --body "$body" --label sbb-validation-failed
  fi
}
# Parse .gitmodules and check only registered submodule gitlinks.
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
    skipped=$((skipped+1)); printf '| %s | SKIP | Unsupported URL or tracking branch |\n' "$name" >> "$summary"
    continue
  fi
  checked=$((checked+1))
  remote="$(timeout 40 git ls-remote "$url" "refs/heads/$tracking" 2>/dev/null | awk 'NR==1 {print $1}' || true)"
  if [[ "$remote" == "$old" ]]; then
    unchanged=$((unchanged+1)); printf '| %s | UNCHANGED | %s |\n' "$name" "${old:0:12}" >> "$summary"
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
      [[ -n "$detail" ]] || detail='Checkout failed or remote branch moved'
    fi
    rm -rf "$tmp"
  fi
  if [[ -n "$detail" ]]; then
    failed=$((failed+1)); printf '| %s | FAIL | %s |\n' "$name" "$detail" >> "$summary"
    notify_failure "$name" "$old" "${remote:-unavailable}" "$detail"
    continue
  fi
  passed=$((passed+1)); printf '| %s | PASS | %s to %s |\n' "$name" "${old:0:12}" "${remote:0:12}" >> "$summary"
  [[ "$dry" == false ]] || continue
  branch="automation/sbb-$name"
  existing="$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')"
  if [[ -n "$existing" ]]; then
    echo "Existing PR #$existing for $name; no duplicate created."
    continue
  fi
  # Do not overwrite a remote branch; a stale branch requires maintainer attention.
  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    echo "::warning::Branch $branch already exists; skipping $name"
    continue
  fi
  git switch --quiet -C "$branch" "origin/$base"
  git update-index --add --cacheinfo "160000,$remote,$path"
  git commit --quiet -m "Update SBB $name to ${remote:0:12}"
  git push --quiet origin "HEAD:refs/heads/$branch"
  gh pr create -R "$repo" --base "$base" --head "$branch" \
    --title "Update SBB: $name" \
    --body "Automated update of existing submodule $path from $old to $remote. Preliminary validation passed. **Maintainer review and manual merge required.** The PR validation workflow must also pass."
  prs=$((prs+1))
  git switch --quiet "$base"
done < <(git config -f .gitmodules --name-only --get-regexp '^submodule\..*\.path$')
{
  echo '## Xplore SBB update scan'
  echo "Checked: $checked | Unchanged: $unchanged | Passed: $passed | Failed: $failed | Skipped: $skipped | PRs created: $prs"
  echo ''
  cat "$summary"
} >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
if [[ "$failed" -gt 0 ]]; then
    echo "::error::$failed SBB update(s) failed validation."
    exit 1
fi

echo "All checked SBB updates passed validation."
exit 0

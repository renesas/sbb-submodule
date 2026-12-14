#!/usr/bin/env bash
# Scan registered SBB submodules, validate upstream updates, and open/merge PRs.
# PAT-authenticated merges can trigger downstream push workflows.
set -Eeuo pipefail

# Configuration comes from the calling GitHub Actions workflow.
repo="${REPO:-${GITHUB_REPOSITORY:-}}"
base="${BASE_BRANCH:-main}"
dry="${DRY_RUN:-true}"
filter="${SBB_FILTER:-}"
validator="${SBB_VALIDATOR:-.github/scripts/validate-sbb-directory.sh}"
[[ -n "$repo" && -n "${GH_TOKEN:-}" ]] || { echo '::error::Missing repository or AUTO_MERGE_TOKEN'; exit 1; }
[[ "$dry" == true || "$dry" == false ]] || { echo '::error::DRY_RUN must be true or false'; exit 1; }
[[ -f "$validator" ]] || { echo "::error::Missing validator $validator"; exit 1; }

# Ensure origin uses the PAT provided by checkout; never print credentials.
git fetch -q origin "$base"

# Counters summarize validation outcomes and pull request activity.
passed=0; failed=0; unchanged=0; created=0; merged=0; skipped=0
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"

# Discover registered submodules from .gitmodules.
mapfile -t keys < <(git config -f .gitmodules --name-only --get-regexp '^submodule\..*\.path$' || true)
[[ ${#keys[@]} -gt 0 ]] || { echo '::error::No submodules registered'; exit 1; }
for key in "${keys[@]}"; do
  path=$(git config -f .gitmodules --get "$key")
  name="${path##*/}"
  [[ -z "$filter" || "$filter" == "$name" || "$filter" == "$path" ]] || continue
  echo "::group::Checking $path"
  
  # Refresh parent after previous PR merges, so subsequent PRs use current main.
  git fetch -q origin "$base"
  git reset --hard -q "origin/$base"
  old=$(git rev-parse "HEAD:$path" 2>/dev/null || true)
  section="${key#submodule.}"; section="${section%.path}"
  url=$(git config -f .gitmodules --get "submodule.$section.url" || true)
  track=$(git config -f .gitmodules --get "submodule.$section.branch" || echo main)
  if [[ ! "$old" =~ ^[0-9a-f]{40}$ || -z "$url" ]]; then
    echo "::error::Invalid submodule configuration for $path"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  # Resolve the latest commit on the configured upstream tracking branch.
  remote=""
  # Use GraphQL only when repository URL and tracked branch agree.
  # Unknown results use the original git ls-remote path.
  if [[ -n "${GRAPHQL_REPORT:-}" && -s "$GRAPHQL_REPORT" ]]; then
    gql=$(jq -c --arg path "$path" '.[] | select(.path == $path)' "$GRAPHQL_REPORT" | head -n 1)
    if [[ -n "$gql" ]]; then
      gql_url=$(jq -r '.url // ""' <<< "$gql")
      gql_branch=$(jq -r '.branch // ""' <<< "$gql")
      gql_sha=$(jq -r '.latest // ""' <<< "$gql")
      if [[ "$gql_url" == "$url" && "$gql_branch" == "$track" && "$gql_sha" =~ ^[0-9a-f]{40}$ ]]; then
        remote="$gql_sha"
        echo "[GRAPHQL] $name: $remote"
      fi
    fi
  fi
  if [[ -z "$remote" ]]; then
    echo "[FALLBACK] git ls-remote: $name"
    remote=$(git ls-remote "$url" "refs/heads/$track" | awk 'NR==1 {print $1}')
  fi
  if [[ ! "$remote" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Cannot resolve upstream $track for $name"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  if [[ "$old" == "$remote" ]]; then echo "Unchanged: $name"; ((unchanged+=1)); echo '::endgroup::'; continue; fi
  echo "Update: $name $old -> $remote"
  
  # Validate a detached checkout before making any repository changes.
  tmp=$(mktemp -d)
  if ! git clone -q --no-checkout "$url" "$tmp/sbb" || ! git -C "$tmp/sbb" fetch -q origin "$remote" || ! git -C "$tmp/sbb" checkout -q --detach "$remote"; then
    echo "::error::Checkout failed: $name"; ((failed+=1)); rm -rf "$tmp"; echo '::endgroup::'; continue
  fi
  if ! bash "$validator" "$tmp/sbb"; then
    echo "::error::Validation failed: $name"; ((failed+=1)); rm -rf "$tmp"; echo '::endgroup::'; continue
  fi
  rm -rf "$tmp"; ((passed+=1))
  
  # Dry-run stops before branch creation, PR creation, and merging.
  if [[ "$dry" == true ]]; then echo "[DRY RUN] Would create PR and merge $name"; echo '::endgroup::'; continue; fi
  
  # Unique per-SHA branch avoids overwriting old/orphan automation branches.
  branch="automation/sbb-${name//[^a-zA-Z0-9._-]/-}-${remote:0:12}"
  existing=$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')
  if [[ -n "$existing" ]]; then
    echo "::warning::Existing PR #$existing; do not auto-merge unverified changes"; ((skipped+=1)); echo '::endgroup::'; continue
  fi
  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    echo "::warning::Existing branch $branch without PR; preserving"; ((skipped+=1)); echo '::endgroup::'; continue
  fi
  
  # Build the gitlink update on an isolated worktree.
  work=$(mktemp -d)
  if ! git worktree add -q -b "$branch" "$work" "origin/$base"; then
    echo "::error::Cannot create worktree"; ((failed+=1)); rmdir "$work" || true; echo '::endgroup::'; continue
  fi
  if ! (cd "$work" && git update-index --add --cacheinfo "160000,$remote,$path" && git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -qm "Update SBB $name to $remote" && git push -q origin "HEAD:refs/heads/$branch"); then
    echo "::error::Failed to push branch $branch"; ((failed+=1)); git worktree remove --force "$work" || true; git branch -D "$branch" || true; echo '::endgroup::'; continue
  fi
  git worktree remove --force "$work"; git branch -D "$branch" >/dev/null || true
  if ! pr_url=$(gh pr create -R "$repo" --base "$base" --head "$branch" --title "Update SBB: $name" --body "Automated submodule update $old -> $remote. Preliminary validation passed."); then
    echo "::error::PR creation failed"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  pr="${pr_url##*/}"; ((created+=1)); echo "Created $pr_url"
  
  # Restrict unattended merging to test repository until required PR checks are enforced.
  if [[ "$repo" == renesas/sbb-submodule ]]; then
    if gh pr merge "$pr" -R "$repo" --squash --delete-branch; then
      ((merged+=1)); echo "Merged PR #$pr; PAT-authenticated push will trigger Request upload projects"
    else
      echo "::error::PR merge failed #$pr"; ((failed+=1))
    fi
  else
    echo "Manual merge required outside test repository"
  fi
  echo '::endgroup::'
done

# Write one Markdown summary after all selected SBBs have been processed.
# Use the validated-update counter ($passed), not an undefined $validated variable.
# $summary falls back to /dev/null for local executions outside GitHub Actions.
{
  echo '## SBB Update Scan Summary'
  echo
  echo '**Authentication:** Classic PAT'
  echo "**Dry run:** $dry"
  echo
  echo '### Scan Results'
  echo '| Result | Count |'
  echo '|---|---:|'
  echo "| Unchanged | $unchanged |"
  echo "| Validated updates | $passed |"
  echo "| Skipped | $skipped |"
  echo "| Failed | $failed |"
  echo
  echo '### Pull Request Activity'
  echo '| Activity | Count |'
  echo '|---|---:|'
  echo "| PRs created | $created |"
  echo "| PRs merged | $merged |"
  echo

  # Prioritize errors and skipped updates over a partial merge success.
  if (( failed > 0 )); then
    echo '**Status:** Completed with errors. Review failed SBBs.'
  elif (( skipped > 0 )); then
    echo '**Status:** Completed with skipped updates. Review warnings.'
  elif [[ "$dry" == true ]] && (( passed > 0 )); then
    echo '**Status:** Updates detected (dry run). No changes applied.'
  elif (( merged > 0 )); then
    echo '**Status:** SBB updates merged successfully.'
  elif (( passed == 0 )); then
    echo '**Status:** All selected SBBs are up to date.'
  else
    echo '**Status:** Validated updates are pending merge or manual action.'
  fi
} >> "$summary"

# Return failure to GitHub Actions if any SBB failed validation or processing.
if (( failed > 0 )); then exit 1; fi

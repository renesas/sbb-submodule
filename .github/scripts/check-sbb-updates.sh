#!/usr/bin/env bash
# Scan registered SBB submodules, validate upstream updates, and open/merge PRs.
# PAT-authenticated merges can trigger downstream push workflows.
set -Eeuo pipefail

# Configuration comes from the calling GitHub Actions workflow.
repo="${REPO:-${GITHUB_REPOSITORY:-}}"
base="${BASE_BRANCH:-main}"
# Set AUTO_MERGE_REPOS to a comma-separated list of repositories allowed to request auto-merge.
# Defaults cover production Xplore and the sbb-submodule test repository.
auto_merge_repos="${AUTO_MERGE_REPOS:-renesas/xplore,renesas/sbb-submodule}"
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
# Collect validated gitlink changes before creating any PRs.
candidates=$(mktemp)
trap 'rm -f "$candidates"' EXIT
for key in "${keys[@]}"; do
  path=$(git config -f .gitmodules --get "$key")
  name="${path##*/}"
  [[ -z "$filter" || "$filter" == "$name" || "$filter" == "$path" ]] || continue
  echo "::group::Checking $path"
  old=$(git rev-parse "HEAD:$path" 2>/dev/null || true)
  section="${key#submodule.}"; section="${section%.path}"
  url=$(git config -f .gitmodules --get "submodule.$section.url" || true)
  track=$(git config -f .gitmodules --get "submodule.$section.branch" || echo main)
  if [[ ! "$old" =~ ^[0-9a-f]{40}$ || -z "$url" ]]; then
    echo "::error::Invalid submodule configuration for $path"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  remote=""
  if [[ -n "${GRAPHQL_REPORT:-}" && -s "$GRAPHQL_REPORT" ]]; then
    gql=$(jq -c --arg path "$path" '.[] | select(.path == $path)' "$GRAPHQL_REPORT" | head -n 1)
    if [[ -n "$gql" ]]; then
      gql_url=$(jq -r '.url // ""' <<< "$gql")
      gql_branch=$(jq -r '.branch // ""' <<< "$gql")
      gql_sha=$(jq -r '.latest // ""' <<< "$gql")
      if [[ "$gql_url" == "$url" && "$gql_branch" == "$track" && "$gql_sha" =~ ^[0-9a-f]{40}$ ]]; then
        remote="$gql_sha"
        echo "[GRAPHQL] $name $remote"
      fi
    fi
  fi
  if [[ -z "$remote" ]]; then
    echo "[FALLBACK] git ls-remote $name"
    remote=$(git ls-remote "$url" "refs/heads/$track" | awk 'NR==1 {print $1}')
  fi
  if [[ ! "$remote" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Cannot resolve upstream $track for $name"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  if [[ "$old" == "$remote" ]]; then
    echo "Unchanged: $name"; ((unchanged+=1)); echo '::endgroup::'; continue
  fi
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
  
  printf '%s\t%s\t%s\n' "$path" "$old" "$remote" >> "$candidates"
  echo '::endgroup::'
done

# Each batch produces one PR and one merge/push to main. A push can contain
# multiple gitlink changes; request-upload-projects.yml handles them separately.
batch_size="${BATCH_SIZE:-10}"
[[ "$batch_size" =~ ^[1-9][0-9]*$ ]] && (( batch_size <= 50 )) || {
  echo '::error::BATCH_SIZE must be between 1 and 50'; exit 1;
}
if [[ "$dry" == true ]]; then
  echo "[DRY RUN] $(wc -l < "$candidates") validated SBB updates; no PR or merge"
else
  mapfile -t updates < "$candidates"
  for ((start=0; start<${#updates[@]}; start+=batch_size)); do
    chunk=("${updates[@]:start:batch_size}")
    # Refresh base between batches to avoid conflicts with prior merges.
    git fetch -q origin "$base"
    git reset --hard -q "origin/$base"
    fingerprint=$(printf '%s\n' "${chunk[@]}" | sha256sum | cut -c1-12)
    branch="automation/sbb-batch-${fingerprint}"
    existing=$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')
    if [[ -n "$existing" ]]; then
      echo "::warning::Batch PR #$existing already exists"; ((skipped+=${#chunk[@]})); continue
    fi
    if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
      echo "::warning::Batch branch $branch already exists"; ((skipped+=${#chunk[@]})); continue
    fi
    work=$(mktemp -d)
    if ! git worktree add -q -b "$branch" "$work" "origin/$base"; then
      echo '::error::Cannot create batch worktree'; ((failed+=${#chunk[@]})); rmdir "$work" || true; continue
    fi
    body=$(mktemp)
    printf 'Validated SBB submodule updates (batch of %s):\n\n' "${#chunk[@]}" > "$body"
    ok=true
    for item in "${chunk[@]}"; do
      IFS=$'\t' read -r path old remote <<< "$item"
      if ! git -C "$work" update-index --add --cacheinfo "160000,$remote,$path"; then ok=false; break; fi
      printf -- '- `%s`: `%s` -> `%s`\n' "$path" "$old" "$remote" >> "$body"
    done
    if [[ "$ok" != true ]] || ! git -C "$work" -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -qm "Update ${#chunk[@]} SBB submodules" || ! git -C "$work" push -q origin "HEAD:refs/heads/$branch"; then
      echo "::error::Batch commit/push failed"; ((failed+=${#chunk[@]}))
      git worktree remove --force "$work" || true; git branch -D "$branch" >/dev/null 2>&1 || true
      rm -f "$body"; continue
    fi
    git worktree remove --force "$work"; git branch -D "$branch" >/dev/null 2>&1 || true
    if ! pr_url=$(gh pr create -R "$repo" --base "$base" --head "$branch" --title "Update ${#chunk[@]} SBB submodules" --body-file "$body"); then
      echo '::error::Batch PR creation failed'; ((failed+=${#chunk[@]})); rm -f "$body"; continue
    fi
    rm -f "$body"
    pr="${pr_url##*/}"; ((created+=1)); echo "Created batch PR $pr_url"
    if [[ ",$auto_merge_repos," == *",$repo,"* ]]; then
      # Native auto-merge must honor required checks and review rules.
      if gh pr merge "$pr" -R "$repo" --auto --squash --delete-branch; then
        echo "Auto-merge requested for batch PR #$pr; R365 dispatches follow its eventual merge"
      else
        echo "::warning::PR #$pr remains open; enable branch protection and auto-merge or merge after review"
      fi
    else
      echo "Manual approval/merge required outside test repository"
    fi
  done
fi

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
  echo "| PRs merged in this run | $merged |"
  echo "| Batch size | $batch_size |"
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
  elif (( created > 0 )); then
    echo '**Status:** Batch PRs created; awaiting required checks and merge.'
  elif (( passed == 0 )); then
    echo '**Status:** All selected SBBs are up to date.'
  else
    echo '**Status:** Validated updates are pending merge or manual action.'
  fi
} >> "$summary"

# Return failure to GitHub Actions if any SBB failed validation or processing.
if (( failed > 0 )); then exit 1; fi

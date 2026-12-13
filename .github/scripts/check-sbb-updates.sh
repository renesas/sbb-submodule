#!/usr/bin/env bash
# Check existing SBB submodules, validate updates, and manage update PRs.
# Immediate merge is restricted to renesas/sbb-submodule (test repository).
set -Eeuo pipefail

repo="${REPO:-${GITHUB_REPOSITORY:-}}"
base="${BASE_BRANCH:-main}"
dry="${DRY_RUN:-true}"
filter="${SBB_FILTER:-}"
validator="${SBB_VALIDATOR:-.github/scripts/validate-sbb-directory.sh}"
[[ -n "$repo" ]] || { echo '::error::REPO is required'; exit 1; }
[[ "$dry" == true || "$dry" == false ]] || { echo '::error::DRY_RUN must be true or false'; exit 1; }
[[ -n "${GH_TOKEN:-}" ]] || { echo '::error::GH_TOKEN is required'; exit 1; }
[[ -f "$validator" ]] || { echo "::error::Missing validator: $validator"; exit 1; }

# Do not let one bad submodule abort the whole scan.
failed=0; passed=0; unchanged=0; prs=0; merged=0; skipped=0
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
printf '\n## SBB update scan\n\nRepository: `%s` | Dry run: `%s`\n\n' "$repo" "$dry" >> "$summary"

# Discover submodules from .gitmodules, preserving paths containing spaces.
mapfile -t keys < <(git config -f .gitmodules --name-only --get-regexp '^submodule\..*\.path$' || true)
for key in "${keys[@]}"; do
  path=$(git config -f .gitmodules --get "$key")
  name="${path##*/}"
  [[ -z "$filter" || "$filter" == "$name" || "$filter" == "$path" ]] || continue
  branch="automation/sbb-${name//[^a-zA-Z0-9._-]/-}"
  echo "::group::Checking $path"
  old=$(git rev-parse "HEAD:$path" 2>/dev/null || true)
  if [[ ! "$old" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::warning::Missing gitlink for $path"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  section="${key#submodule.}"; section="${section%.path}"
  url=$(git config -f .gitmodules --get "submodule.$section.url" || true)
  track=$(git config -f .gitmodules --get "submodule.$section.branch" || echo main)
  [[ -n "$url" ]] || { echo "::warning::No URL for $path"; ((failed+=1)); echo '::endgroup::'; continue; }
  remote=$(git ls-remote "$url" "refs/heads/$track" | awk 'NR==1 {print $1}')
  if [[ ! "$remote" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::warning::Cannot resolve $url branch $track"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  if [[ "$old" == "$remote" ]]; then
    echo "Unchanged: $name"; ((unchanged+=1)); echo '::endgroup::'; continue
  fi
  echo "Update: $name $old -> $remote"

  # Validate the exact proposed commit in a temporary checkout, not the old gitlink.
  tmp=$(mktemp -d)
  if ! git clone -q --no-checkout "$url" "$tmp/sbb" ||
     ! git -C "$tmp/sbb" fetch -q origin "$remote" ||
     ! git -C "$tmp/sbb" checkout -q --detach "$remote"; then
    echo "::error::Cannot check out $name at $remote"; ((failed+=1)); rm -rf "$tmp"; echo '::endgroup::'; continue
  fi
  if ! bash "$validator" "$tmp/sbb"; then
    echo "::error::Validation failed: $name"; ((failed+=1))
    if [[ "$dry" == false ]]; then
      gh issue create -R "$repo" --title "[SBB Update Failed] $name" \
        --body "Validation failed for \`$path\`: \`$old\` -> \`$remote\`. Run: ${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-$repo}/actions/runs/${GITHUB_RUN_ID:-unknown}" || true
    fi
    rm -rf "$tmp"; echo '::endgroup::'; continue
  fi
  rm -rf "$tmp"; ((passed+=1))

  # Locate an existing open PR by its branch, then verify the PR's exact changes.
  pr=$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')
  branch_exists=false
  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then branch_exists=true; fi

  if [[ "$dry" == true ]]; then
    echo "[DRY RUN] Validated $name; existing PR=${pr:-none}; remote branch=$branch_exists; no writes."
    echo '::endgroup::'; continue
  fi

  # Existing PR is reusable ONLY when its base, head, changed file set and gitlink match.
  if [[ -n "$pr" ]]; then
    pr_base=$(gh pr view "$pr" -R "$repo" --json baseRefName --jq .baseRefName)
    pr_head=$(gh pr view "$pr" -R "$repo" --json headRefName --jq .headRefName)
    pr_files=$(gh api "repos/$repo/pulls/$pr/files" --paginate --jq '.[].filename')
    pr_sha=$(gh api "repos/$repo/pulls/$pr" --jq .head.sha)
    # Read gitlink from PR head tree; ensure only the expected path changed.
    link=$(gh api -X GET "repos/$repo/git/trees/$pr_sha" -f recursive=1 --jq ".tree[] | select(.path == \"$path\" and .mode == \"160000\") | .sha" 2>/dev/null || true)
    if [[ "$pr_base" != "$base" || "$pr_head" != "$branch" || "$pr_files" != "$path" || "$link" != "$remote" ]]; then
      echo "::warning::Existing PR #$pr is stale or contains unvalidated changes; refusing merge."
      ((skipped+=1)); echo '::endgroup::'; continue
    fi
    echo "Reusing validated PR #$pr"
  else
    # Orphan automation branch: reuse if it already contains the exact validated gitlink.
    # If stale, replace ONLY a single-file, automation-authored branch, using a lease.
    if [[ "$branch_exists" == true ]]; then
      git fetch -q origin "refs/heads/$branch:refs/remotes/origin/$branch"
      orphan_sha=$(git rev-parse "refs/remotes/origin/$branch")
      orphan_files=$(git diff --name-only "origin/$base...$orphan_sha")
      orphan_link=$(git rev-parse "$orphan_sha:$path" 2>/dev/null || true)
      orphan_subject=$(git log -1 --format=%s "$orphan_sha")
      if [[ "$orphan_files" != "$path" || ! "$orphan_link" =~ ^[0-9a-f]{40}$ ||
            "$orphan_subject" != "Update SBB $name to "* ]]; then
        echo "::warning::Orphan $branch has unexpected changes; refusing to overwrite."
        ((skipped+=1)); echo '::endgroup::'; continue
      fi
      if [[ "$orphan_link" == "$remote" ]]; then
        echo "Reusing validated orphan branch $branch at $remote"
        if ! pr_url=$(gh pr create -R "$repo" --base "$base" --head "$branch" \
          --title "Update SBB: $name" --body "Validated submodule update to $remote."); then
          echo "::error::Cannot create PR for existing branch"; ((failed+=1)); echo '::endgroup::'; continue
        fi
        pr="${pr_url##*/}"; ((prs+=1))
      else
        echo "Refreshing stale automation branch with lease: $orphan_link -> $remote"
        # Delete only the remote ref after proving it has not changed, then create
        # a new update commit below. This avoids clobbering concurrent edits.
        if ! git push --force-with-lease="refs/heads/$branch:$orphan_sha" origin ":refs/heads/$branch"; then
          echo "::error::Branch changed concurrently; retry later"; ((failed+=1)); echo '::endgroup::'; continue
        fi
        branch_exists=false
      fi
    fi
    if [[ -z "$pr" ]]; then
    work=$(mktemp -d)
    # Isolated worktree keeps the scan's checkout unchanged.
    if ! git worktree add -q -b "$branch" "$work" "origin/$base"; then
      echo "::error::Cannot create branch $branch"; ((failed+=1)); rmdir "$work" 2>/dev/null || true; echo '::endgroup::'; continue
    fi
    (cd "$work" && git update-index --add --cacheinfo "160000,$remote,$path" &&
      git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -qm "Update SBB $name to $remote" &&
      git push -q origin "HEAD:refs/heads/$branch") || {
      echo "::error::Cannot push update branch $branch"; ((failed+=1)); git worktree remove --force "$work" || true; git branch -D "$branch" || true; echo '::endgroup::'; continue;
    }
    git worktree remove --force "$work"; git branch -D "$branch" >/dev/null || true
    if ! pr_url=$(gh pr create -R "$repo" --base "$base" --head "$branch" \
      --title "Update SBB: $name" \
      --body "Updates \`$path\` from \`$old\` to \`$remote\`. Preliminary validation passed."); then
      echo "::error::PR creation failed for $name"; ((failed+=1)); echo '::endgroup::'; continue
    fi
    pr="${pr_url##*/}"; ((prs+=1)); echo "Created $pr_url"
    fi
  fi

  if [[ "$repo" == 'renesas/sbb-submodule' ]]; then
    if gh pr merge "$pr" -R "$repo" --squash --delete-branch; then
      echo "Merged PR #$pr"; ((merged+=1))
      # GITHUB_TOKEN does not trigger downstream push workflows after this merge.
      # Dispatch publishing explicitly for the SBB that was just merged.
      if gh workflow run request-upload-projects.yml \
          --repo "$repo" \
          --ref "$base" \
          -f sbb="$name"; then
        echo "Dispatched project upload for $name"
      else
        echo "::error::Failed to dispatch project upload for $name"
        ((failed+=1))
      fi
      # Keep subsequent SBB updates based on the latest merged main.
      git fetch -q origin "$base" && git reset --hard -q "origin/$base"
    else
      echo "::error::Merge failed for PR #$pr"; ((failed+=1))
    fi
  else
    echo "Manual merge required for PR #$pr outside test repository."
  fi
  echo '::endgroup::'
done

printf '| Validated | Unchanged | PRs created | Merged | Skipped | Failed |\n|---:|---:|---:|---:|---:|---:|\n| %s | %s | %s | %s | %s | %s |\n' "$passed" "$unchanged" "$prs" "$merged" "$skipped" "$failed" >> "$summary"
echo "Validated=$passed unchanged=$unchanged created=$prs merged=$merged skipped=$skipped failed=$failed"
if ((failed > 0)); then echo "::error::$failed SBB update(s) failed"; exit 1; fi

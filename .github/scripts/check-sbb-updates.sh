#!/usr/bin/env bash
# Check SBB updates, validate, create PRs and dispatch R365 publishing after merge.
set -Eeuo pipefail
repo="${REPO:-${GITHUB_REPOSITORY:-}}"
base="${BASE_BRANCH:-main}"
dry="${DRY_RUN:-true}"
filter="${SBB_FILTER:-}"
environment="${R365_ENVIRONMENT:-Dev}"
upload_workflow="${UPLOAD_WORKFLOW:-request-upload-projects.yml}"
validator="${SBB_VALIDATOR:-.github/scripts/validate-sbb-directory.sh}"
[[ -n "$repo" && -n "${GH_TOKEN:-}" ]] || { echo '::error::Missing REPO or GH_TOKEN'; exit 1; }
[[ "$dry" == true || "$dry" == false ]] || { echo '::error::Invalid DRY_RUN'; exit 1; }
[[ "$environment" == Dev || "$environment" == UAT || "$environment" == Prod ]] || { echo '::error::Invalid R365_ENVIRONMENT'; exit 1; }
[[ -f "$validator" ]] || { echo "::error::Missing $validator"; exit 1; }
failed=0; passed=0; unchanged=0; created=0; merged=0; dispatched=0; skipped=0
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
echo "[CONFIG] repo=$repo base=$base filter=${filter:-ALL} dry_run=$dry environment=$environment"
mapfile -t keys < <(git config -f .gitmodules --name-only --get-regexp '^submodule\..*\.path$' || true)
for key in "${keys[@]}"; do
  path=$(git config -f .gitmodules --get "$key")
  name="${path##*/}"
  [[ -z "$filter" || "$filter" == "$name" || "$filter" == "$path" ]] || continue
  section="${key#submodule.}"; section="${section%.path}"
  url=$(git config -f .gitmodules --get "submodule.$section.url" || true)
  track=$(git config -f .gitmodules --get "submodule.$section.branch" || echo main)
  old=$(git rev-parse "HEAD:$path" 2>/dev/null || true)
  branch="automation/sbb-${name//[^a-zA-Z0-9._-]/-}"
  echo "::group::Checking $path"
  if [[ ! "$old" =~ ^[0-9a-f]{40}$ || -z "$url" ]]; then
    echo "::error::Invalid registered submodule $path"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  remote=$(git ls-remote "$url" "refs/heads/$track" | awk 'NR==1 {print $1}')
  if [[ ! "$remote" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Cannot resolve $name tracking branch $track"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  if [[ "$old" == "$remote" ]]; then echo "Unchanged: $name"; ((unchanged+=1)); echo '::endgroup::'; continue; fi
  echo "Update: $name $old -> $remote"
  temp=$(mktemp -d)
  if ! git clone -q --no-checkout "$url" "$temp/sbb" || ! git -C "$temp/sbb" fetch -q origin "$remote" || ! git -C "$temp/sbb" checkout -q --detach "$remote"; then
    echo "::error::Unable to check out $name"; ((failed+=1)); rm -rf "$temp"; echo '::endgroup::'; continue
  fi
  if ! bash "$validator" "$temp/sbb"; then
    echo "::error::Validation failed for $name"; ((failed+=1)); rm -rf "$temp"; echo '::endgroup::'; continue
  fi
  rm -rf "$temp"; ((passed+=1))
  if [[ "$dry" == true ]]; then echo "[DRY RUN] Would create and merge PR for $name; publishing environment=$environment"; echo '::endgroup::'; continue; fi
  existing=$(gh pr list -R "$repo" --state open --head "$branch" --json number --jq '.[0].number // empty')
  if [[ -n "$existing" ]]; then
    echo "::warning::Existing PR #$existing for $name; review manually to avoid merging unvalidated changes"
    ((skipped+=1)); echo '::endgroup::'; continue
  fi
  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    echo "::warning::Existing orphan branch $branch; preserving it for manual review"
    ((skipped+=1)); echo '::endgroup::'; continue
  fi
  work=$(mktemp -d)
  if ! git worktree add -q -b "$branch" "$work" "origin/$base"; then
    echo "::error::Could not create $branch"; ((failed+=1)); rmdir "$work" || true; echo '::endgroup::'; continue
  fi
  if ! (cd "$work" && git update-index --add --cacheinfo "160000,$remote,$path" && git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -qm "Update SBB $name to $remote" && git push -q origin "HEAD:refs/heads/$branch"); then
    echo "::error::Could not push update branch"; ((failed+=1)); git worktree remove --force "$work" || true; git branch -D "$branch" || true; echo '::endgroup::'; continue
  fi
  git worktree remove --force "$work"; git branch -D "$branch" >/dev/null || true
  if ! pr_url=$(gh pr create -R "$repo" --base "$base" --head "$branch" --title "Update SBB: $name" --body "Validated SBB update $old -> $remote"); then
    echo "::error::Could not create PR"; ((failed+=1)); echo '::endgroup::'; continue
  fi
  pr="${pr_url##*/}"; ((created+=1)); echo "Created $pr_url"
  if [[ "$repo" == renesas/sbb-submodule ]]; then
    if gh pr merge "$pr" -R "$repo" --squash --delete-branch; then
      ((merged+=1)); echo "Merged PR #$pr"
      if gh workflow run "$upload_workflow" -R "$repo" --ref "$base" -f sbb="$name" -f environment="$environment" -f dry_run="$dry" -f upload_scope=changed; then
        ((dispatched+=1)); echo "[DISPATCH] $name environment=$environment dry_run=$dry"
      else
        echo "::error::R365 dispatch failed for $name"; ((failed+=1))
      fi
      git fetch -q origin "$base" && git reset --hard -q "origin/$base"
    else
      echo "::error::Merge failed for PR #$pr"; ((failed+=1))
    fi
  else
    echo "Manual merge required outside test repository"
  fi
  echo '::endgroup::'
done
{
  echo '## SBB update scan'
  echo "- R365 environment: **$environment**"
  echo "- Dry run: **$dry**"
  echo "- Validated: **$passed**, Unchanged: **$unchanged**, PRs created: **$created**, Merged: **$merged**, Upload dispatches: **$dispatched**, Skipped: **$skipped**, Failed: **$failed**"
} >> "$summary"
echo "Validated=$passed unchanged=$unchanged created=$created merged=$merged dispatched=$dispatched skipped=$skipped failed=$failed"
if (( failed > 0 )); then exit 1; fi

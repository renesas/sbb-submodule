#!/usr/bin/env bash
# Legacy entrypoint retired: candidate discovery never creates or merges PRs.
set -euo pipefail
echo '::error::Legacy check-sbb-updates.sh disabled. Run sync-sbb-submodule-updates.yml for candidate discovery; use SBB Update Request issues to create reviewed PRs.'
exit 1

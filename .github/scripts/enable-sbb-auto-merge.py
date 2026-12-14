#!/usr/bin/env python3
"""Best-effort auto-merge setup after a successfully created SBB PR.

A missing branch protection rule or disabled auto-merge is not a PR creation
failure. Never fall back to an immediate merge.
"""
import argparse
import os
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--pr', required=True)
    args = parser.parse_args()
    if not os.getenv('GH_TOKEN'):
        parser.error('GH_TOKEN is required')
    result = subprocess.run(
        ['gh', 'pr', 'merge', args.pr, '--repo', args.repo,
         '--auto', '--squash', '--delete-branch'],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode == 0:
        print(f'[PASS] Auto-merge enabled for {args.pr}. Waiting for required reviews and checks.')
        return 0
    # The PR already exists. Report the issue, but do not mark PR creation failed.
    reason = (result.stderr or result.stdout).strip()
    print(f'::warning::PR {args.pr} created, but auto-merge was not enabled: {reason}')
    print('::warning::Review the PR and configure main branch protection (required review and checks), then enable auto-merge manually.')
    return 0


if __name__ == '__main__':
    sys.exit(main())

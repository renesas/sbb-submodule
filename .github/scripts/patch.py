from pathlib import Path
p=Path('/mnt/data/_repo_work')
def edit(n,old,new):
 f=p/n;s=f.read_text();assert old in s,(n,old);f.write_text(s.replace(old,new))
# Centralize repo defaults while preserving Xplore and test support
edit('check-sbb-updates.sh','base="${BASE_BRANCH:-main}"','base="${BASE_BRANCH:-main}"\n# Set AUTO_MERGE_REPOS to a comma-separated list of repositories allowed to request auto-merge.\n# Defaults cover production Xplore and the sbb-submodule test repository.\nauto_merge_repos="${AUTO_MERGE_REPOS:-renesas/xplore,renesas/sbb-submodule}"')
edit('check-sbb-updates.sh','if [[ "$repo" == "renesas/sbb-submodule" ||\n          "$repo" == "renesas/xplore" ]]; then','if [[ ",$auto_merge_repos," == *",$repo,"* ]]; then')
edit('sync-sbb-submodule-updates.yml','          BATCH_SIZE: "10"','            BATCH_SIZE: "10"\n          AUTO_MERGE_REPOS: ${{ vars.AUTO_MERGE_REPOS || \'renesas/xplore,renesas/sbb-submodule\' }}')
# Make org and documentation host configurable, default renesas
edit('validate-sbb-submission.py','BOARDS = {','OWNER = __import__("os").environ.get("SBB_GITHUB_OWNER", "renesas")\nBOARDS = {')
for a,b in [('https://github.com/renesas/<name>','https://github.com/{OWNER}/<name>'),("f'renesas/{name}'","f'{OWNER}/{name}'"),("f'https://github.com/renesas/{name}.git'","f'https://github.com/{OWNER}/{name}.git'"),("'renesas.github.io'","f'{OWNER}.github.io'"),("f'https://renesas.github.io/{name}/'","f'https://{OWNER}.github.io/{name}/'")]:
 f=p/'validate-sbb-submission.py';s=f.read_text().replace(a,b);f.write_text(s)
# ensure error messages that interpolate owner are f-strings
edit('validate-sbb-submission.py',"raise ValueError('Repository must be https://github.com/{OWNER}/<name>')","raise ValueError(f'Repository must be https://github.com/{OWNER}/<name>')")
edit('validate-sbb-submission.py',"raise ValueError('Documentation URL must be https://renesas.github.io/<SBB Repo Name>/')","raise ValueError(f'Documentation URL must be https://{OWNER}.github.io/<SBB Repo Name>/')")
edit('add-project-card.py','import argparse','import argparse\nimport os')
edit('add-project-card.py','ALLOWED_OWNER = "renesas"','ALLOWED_OWNER = os.environ.get("SBB_GITHUB_OWNER", "renesas")')
edit('remove-project-card.py','import argparse','import argparse\nimport os')
edit('remove-project-card.py',"url = f'https://renesas.github.io/{name}'.lower()","url = f'https://{os.environ.get(\"SBB_GITHUB_OWNER\", \"renesas\")}.github.io/{name}'.lower()")
# PR selection base configurable
edit('select-card-issues.py','import argparse','import argparse\nimport os')
edit('select-card-issues.py',"(pr.get('base') or {}).get('ref') != 'main'","(pr.get('base') or {}).get('ref') != os.environ.get('BASE_BRANCH', 'main')")
# R365 destination configurable
edit('request-upload-projects.yml','          owner: renesas\n          repositories: r365_upload_script','            owner: ${{ vars.R365_UPLOADER_OWNER || github.repository_owner }}\n            repositories: ${{ vars.R365_UPLOADER_REPO || \'r365_upload_script\' }}')
edit('request-upload-projects.yml','          REPO: ${{ github.repository }}\n          ENVIRONMENT:',"            REPO: ${{ github.repository }}\n            UPLOADER_OWNER: ${{ vars.R365_UPLOADER_OWNER || github.repository_owner }}\n            UPLOADER_REPO: ${{ vars.R365_UPLOADER_REPO || 'r365_upload_script' }}\n            ENVIRONMENT:")
edit('request-upload-projects.yml','/repos/renesas/r365_upload_script/dispatches','/repos/$UPLOADER_OWNER/$UPLOADER_REPO/dispatches')
# Dynamic branch in dispatch payload (push remains main by design)
edit('request-upload-projects.yml','source_ref:"main"','source_ref:$ref')
edit('request-upload-projects.yml','--arg scope "$SCOPE" \'{event_type:', '--arg scope "$SCOPE" --arg ref "${GITHUB_REF_NAME:-main}" \'{event_type:')
# workflow configurable environment for owner; preserves default
for n in ('validate-sbb-submission.yml','process-sbb-submission.yml','add-project-card.yml','remove-project-card.yml'):
 f=p/n;s=f.read_text();
 # insert at top-level before permissions
 if 'permissions:' in s:
  s=s.replace('permissions:',"env:\n  SBB_GITHUB_OWNER: ${{ vars.SBB_GITHUB_OWNER || 'renesas' }}\npermissions:",1)
 f.write_text(s)
# Avoid cross-repo collisions in concurrency
for n in ('add-project-card.yml','remove-project-card.yml','remove-sbb-submodule.yml'):
 f=p/n;s=f.read_text().replace('group: xplore-project-card-main','group: project-card-${{ github.repository }}-main').replace('group: xplore-remove-submodule-main','group: remove-submodule-${{ github.repository }}-main');f.write_text(s)
# Fix incorrect error text
edit('deploy-github-pages.yml',"test -f projects.html || { echo '::error::index.html not found'; exit 1; }","test -f projects.html || { echo '::error::projects.html not found'; exit 1; }")

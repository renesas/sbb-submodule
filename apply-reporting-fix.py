#!/usr/bin/env python3
"""Replace only report-lifecycle jobs in existing Xplore workflows.
Compatible with Windows PowerShell/Python 3.12: explicitly reads/writes UTF-8.
Run from the repository root: py .\apply-reporting-fix.py
"""
from pathlib import Path
import re

names = [
    'validate-sbb-submission', 'process-sbb-submission', 'process-sbb-update',
    'validate-xplore-submodules', 'add-project-card', 'request-upload-projects',
]
for stage in names:
    path = Path('.github/workflows') / (stage + '.yml')
    if not path.exists():
        print('MISSING', path)
        continue
    # GitHub Actions YAML may contain emoji and other Unicode characters.
    # Windows cp1252 cannot decode those bytes reliably.
    text = path.read_text(encoding='utf-8-sig')
    marker = '  report-lifecycle:'
    if marker not in text:
        print('MISSING REPORT JOB', path)
        continue
    head, tail = text.split(marker, 1)
    if re.search(r'(?m)^  [A-Za-z0-9_-]+:\s*$', tail):
        raise SystemExit(f'{path}: report-lifecycle is not last; refusing unsafe replacement')
    if 'jobs:' not in head:
        raise SystemExit(f'{path}: jobs section missing')
    upstream = re.findall(r'(?m)^  ([A-Za-z0-9_-]+):\s*$', head.split('jobs:', 1)[1])
    upstream = [name for name in upstream if name != 'report-lifecycle']
    if not upstream:
        raise SystemExit(f'{path}: no upstream jobs found')
    job = '''  report-lifecycle:
    name: Record workflow lifecycle event
    if: always()
    needs: [UPSTREAM]
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - name: Write lifecycle event
        env:
          EVENT_JSON: ${{ toJSON(github.event) }}
          NEEDS_JSON: ${{ toJSON(needs) }}
          REPORT_STAGE: STAGE
          INPUT_ISSUE_NUMBER: ${{ inputs.issue_number || '' }}
        run: python3 .github/scripts/report-sbb-event.py
      - name: Upload lifecycle event
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: xplore-lifecycle-event
          path: lifecycle-event.json
          if-no-files-found: warn
          retention-days: 30
'''.replace('UPSTREAM', ', '.join(upstream)).replace('REPORT_STAGE: STAGE', 'REPORT_STAGE: ' + stage)
    path.write_text(head + job, encoding='utf-8', newline='\n')
    print('UPDATED', path, 'needs:', ', '.join(upstream))

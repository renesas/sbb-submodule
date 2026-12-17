#!/usr/bin/env python3
"""Replace only the report-lifecycle job in six existing workflows.
Run from repository root. Original validation/PR/upload jobs remain byte-for-byte intact.
"""
from pathlib import Path
import re
names=['validate-sbb-submission','process-sbb-submission','process-sbb-update','validate-xplore-submodules','add-project-card','request-upload-projects']
for stage in names:
 path=Path('.github/workflows')/(stage+'.yml')
 if not path.exists():print('MISSING',path);continue
 s=path.read_text()
 marker='  report-lifecycle:'
 if marker not in s:
  print('MISSING REPORT JOB',path);continue
 head,tail=s.split(marker,1)
 if re.search(r'(?m)^  [A-Za-z0-9_-]+:\s*$',tail):
  raise SystemExit(f'{path}: report-lifecycle is not last; refusing unsafe replacement')
 if 'jobs:' not in head:raise SystemExit(f'{path}: jobs section missing')
 keys=re.findall(r'(?m)^  ([A-Za-z0-9_-]+):\s*$',head.split('jobs:',1)[1]);keys=[k for k in keys if k!='report-lifecycle']
 if not keys:raise SystemExit(f'{path}: no upstream jobs found')
 job='''  report-lifecycle:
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
'''.replace('UPSTREAM',', '.join(keys)).replace('REPORT_STAGE: STAGE','REPORT_STAGE: '+stage)
 path.write_text(head+job)
 print('UPDATED',path,'needs:',', '.join(keys))

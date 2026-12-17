#!/usr/bin/env python3
"""Build static, read-only dashboard from append-only JSON event history."""
import json,pathlib,html,argparse,collections
p=argparse.ArgumentParser();p.add_argument('--events',required=True);p.add_argument('--output',required=True);a=p.parse_args()
records=[]
for f in pathlib.Path(a.events).glob('*.json'):
 try:
  r=json.loads(f.read_text());records.append(r)
 except (ValueError,OSError):pass
records.sort(key=lambda r:r.get('timestamp',''),reverse=True)
rows=[]
for r in records[:2000]:
 def esc(key):return html.escape(str(r.get(key) or ''))
 url=str(r.get('workflow_url') or '')
 link=f'<a href="{html.escape(url,quote=True)}" rel="noopener">Run</a>' if url.startswith('https://github.com/') else ''
 rows.append(f'<tr><td>{esc("timestamp")}</td><td>{esc("repository")}</td><td>{esc("sbb_path")}</td><td>{esc("commit_sha")}</td><td>{esc("stage")}</td><td>{esc("status")}</td><td>{esc("environment")}</td><td>{link}</td></tr>')
page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Xplore SBB Workflow History</title><style>body{font:15px system-ui;margin:2rem;color:#172334}input{padding:.7rem;width:min(100%,30rem)}table{border-collapse:collapse;width:100%;margin-top:1rem}td,th{padding:.65rem;border-bottom:1px solid #ddd;text-align:left;overflow-wrap:anywhere}th{background:#eaf1f8}tr:hover{background:#f6f9fc}.scroll{overflow-x:auto}</style><h1>Xplore SBB Workflow History</h1><p>Recorded workflow events. A passed dispatch does not establish a successful R365 upload.</p><label>Filter events <input id="filter" placeholder="SBB, SHA, stage, status, environment"></label><div class="scroll"><table><thead><tr><th>Time (UTC)</th><th>Repository</th><th>SBB</th><th>Commit SHA</th><th>Stage</th><th>Status</th><th>Environment</th><th>Details</th></tr></thead><tbody>'''+''.join(rows)+'''</tbody></table></div><script>const f=document.getElementById('filter');f.addEventListener('input',()=>{const q=f.value.toLowerCase();document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q))})</script></html>'''
pathlib.Path(a.output).parent.mkdir(parents=True,exist_ok=True);pathlib.Path(a.output).write_text(page)
print(f'Generated dashboard from {len(records)} events')

#!/usr/bin/env python3
"""Enumerate all commits between pinned SHA and upstream release tip; never create PRs."""
import csv,json,os,re,subprocess,tempfile
from pathlib import Path

def git(*args,cwd=None,check=True):
    p=subprocess.run(['git',*args],cwd=cwd,capture_output=True,text=True,timeout=240)
    if check and p.returncode: raise RuntimeError(p.stderr.strip() or 'git failed')
    return p.stdout.strip()
def main():
    entries=json.loads(Path(os.environ['GRAPHQL_REPORT']).read_text());out=Path(os.environ['CANDIDATE_DIR']);out.mkdir(parents=True,exist_ok=True)
    rows=[];errors=[];unchanged=0
    for e in entries:
        path=e['path'];url=e['url'];branch=e['branch']
        if os.environ.get('SBB_FILTER') and os.environ['SBB_FILTER'] not in (path,path.rsplit('/',1)[-1]):continue
        if not re.fullmatch(r'software-building-blocks/[A-Za-z0-9][A-Za-z0-9._-]*',path) or not re.fullmatch(r'https://github\.com/renesas/[A-Za-z0-9._-]+(?:\.git)?/?',url,re.I):
            errors.append(f'{path}: unsupported path or URL');continue
        try:
            old=git('rev-parse','HEAD:'+path)
            tip=e.get('latest')
            if not tip or not re.fullmatch(r'[0-9a-f]{40}',tip):
                ls=git('ls-remote',url,'refs/heads/'+branch).split()
                tip=ls[0] if ls else None
            if not tip or not re.fullmatch(r'[0-9a-f]{40}',tip):raise ValueError('Cannot resolve release branch tip')
            if old==tip:unchanged+=1;continue
            with tempfile.TemporaryDirectory() as td:
                git('init','-q',td)
                git('-C',td,'fetch','-q','--no-tags',url,'refs/heads/'+branch)
                git('-C',td,'fetch','-q','--no-tags',url,old)
                if subprocess.run(['git','-C',td,'merge-base','--is-ancestor',old,tip]).returncode:
                    raise ValueError('Pinned SHA not ancestor of branch tip (diverged); maintainer review needed')
                log=git('-C',td,'log','--reverse','--format=%H%x09%aI%x09%s',old+'..'+tip)
                for line in log.splitlines():
                    sha,date,subject=line.split('\t',2)
                    rows.append({'sbb':path.rsplit('/',1)[-1],'path':path,'pinned_sha':old,'candidate_sha':sha,'date':date,'subject':subject.replace('|','/'),'branch':branch,'status':'Available'})
        except (RuntimeError,ValueError,subprocess.TimeoutExpired) as exc:
            errors.append(f'{path}: {exc}')
    (out/'candidates.json').write_text(json.dumps({'candidates':rows,'errors':errors,'unchanged':unchanged},indent=2)+'\n')
    with (out/'candidates.csv').open('w',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=['sbb','path','pinned_sha','candidate_sha','date','subject','branch','status']);writer.writeheader();writer.writerows(rows)
    lines=['# SBB Candidate SHA Dashboard','','Candidate commits are informational. Only contributor-requested SHAs receive PRs. All merges are manual.','',f'- Candidate commits: {len(rows)}',f'- Unchanged SBBs: {unchanged}',f'- Scan errors: {len(errors)}','','| SBB | Pinned SHA | Candidate SHA | Date | Commit |','|---|---|---|---|---|']
    for x in rows[:200]:
        lines.append(f"| {x['sbb']} | `{x['pinned_sha'][:12]}` | [`{x['candidate_sha'][:12]}`](https://github.com/renesas/{x['sbb']}/commit/{x['candidate_sha']}) | {x['date'][:10]} | {x['subject'][:90]} |")
    if len(rows)>200:lines.append(f'\nShowing first 200 of {len(rows)} candidates. Download the CSV artifact for the full inventory.')
    if errors:lines.extend(['','## Scan warnings',*[f'- {e}' for e in errors[:50]]])
    (out/'dashboard.md').write_text('\n'.join(lines)+'\n')
    print(f'[CANDIDATES] {len(rows)} commits, {unchanged} unchanged, {len(errors)} errors')
    if errors:print('::warning::Some SBBs could not be scanned; see report')
if __name__=='__main__':main()

#!/usr/bin/env python3
"""Bounded fresh-context runner and evidence checker. No privilege bypass."""
import argparse, hashlib, json, math, os, re, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
H=ROOT/'embr_harness'
def load(p): return json.loads(p.read_text())
def digest(p):
 with p.open('rb') as f:
  h=hashlib.sha256()
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def check_files(items,root):
 if not isinstance(items,list) or not items: return False
 for item in items:
  try:
   rel=Path(item['path']); path=(root/rel).resolve()
   if rel.is_absolute() or root not in path.parents or not path.is_file() or digest(path)!=item['sha256']: return False
  except (OSError,KeyError,TypeError,ValueError): return False
 return True
def criterion(v,rule):
 if 'eq' in rule:
  e=rule['eq']
  if isinstance(e,bool): return type(v) is bool and v==e
  if isinstance(e,(int,float)) and (type(v) not in (int,float) or not math.isfinite(v)): return False
  if v!=e: return False
 if 'min' in rule or 'max' in rule:
  if type(v) not in (int,float) or not math.isfinite(v): return False
  if 'min' in rule and v<rule['min']: return False
  if 'max' in rule and v>rule['max']: return False
 return True
def evaluate(spec,results,root):
 gates={g['id']:g for g in spec['gates']}; records=results['results']; memo={}; visiting=set()
 def valid(i):
  if i in memo: return memo[i]
  if i in visiting: raise ValueError('cycle in gate graph')
  visiting.add(i); g=gates[i]; r=records.get(i,{})
  ok=(r.get('status')=='VERIFIED' and r.get('verdict')=='PASS' and bool(r.get('verifier')) and bool(re.fullmatch(r'[a-fA-F0-9]{40,64}',str(r.get('revision','')))) and bool(r.get('reproduction_command')) and all(r.get('assertions',{}).get(a) is True for a in g['assertions']) and all(criterion(r.get('metrics',{}).get(k),v) for k,v in g['metrics'].items()) and check_files(r.get('evidence'),root) and check_files(r.get('inputs'),root) and all(valid(d) for d in g['depends_on']))
  visiting.remove(i); memo[i]=bool(ok); return memo[i]
 for i in gates: valid(i)
 return memo
def ready(spec,results,valid):
 return sorted((g for g in spec['gates'] if not valid[g['id']] and results['results'].get(g['id'],{}).get('status')!='BLOCKED_EXTERNAL' and all(valid[d] for d in g['depends_on'])), key=lambda g:(g['priority'],g['id']))
def selftest():
 with tempfile.TemporaryDirectory() as t:
  r=Path(t); f=r/'log'; f.write_text('actual fixture'); item={'path':'log','sha256':digest(f)}
  spec={'gates':[{'id':'a','depends_on':[],'assertions':['test'],'metrics':{'rate':{'min':.9}},'priority':0},{'id':'b','depends_on':['a'],'assertions':[],'metrics':{},'priority':1}]}
  rec={'status':'VERIFIED','verdict':'PASS','verifier':'fixture','revision':'a'*40,'reproduction_command':'fixture','assertions':{'test':True},'metrics':{'rate':.9},'evidence':[item],'inputs':[item]}
  rr={'results':{'a':rec,'b':dict(rec)}}
  assert evaluate(spec,rr,r)=={'a':True,'b':True}
  rec['metrics']['rate']=.8; assert not any(evaluate(spec,rr,r).values())
  rec['metrics']['rate']=.9; f.write_text('changed'); assert not any(evaluate(spec,rr,r).values())
  assert not criterion(True,{'min':1}) and not criterion(float('nan'),{'min':0}) and not criterion(1,{'eq':True})
  assert not check_files([{'path':'../outside','sha256':'x'}],r)
 print('Harness checker fixture self-test PASS (not simulator tests).')
def fingerprint():
 # Includes tracked diff and untracked non-ignored paths. Evidence/state are included separately.
 status=subprocess.run(['git','status','--porcelain=v1','-uall'],cwd=ROOT,capture_output=True,check=True).stdout
 diff=subprocess.run(['git','diff','HEAD','--binary'],cwd=ROOT,capture_output=True).stdout
 head=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True).stdout
 return hashlib.sha256(status+diff+head+(H/'state/results.json').read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser(); p.add_argument('--self-test',action='store_true'); p.add_argument('--check',action='store_true'); p.add_argument('--next',action='store_true'); p.add_argument('--minutes',type=float,default=120); p.add_argument('--iterations',type=int,default=12); p.add_argument('--mode',choices=['default','auto'],default='default'); p.add_argument('--effort',choices=['low','medium','high','max'],default='high'); p.add_argument('--model',default='opus'); p.add_argument('--target',choices=['demo','full'],default='full'); a=p.parse_args()
 if a.self_test: selftest(); return 0
 specpath=H/'spec/gates.json'; resultpath=H/'state/results.json'; original=digest(specpath); runnerhash=digest(Path(__file__))
 def state():
  s=load(specpath); r=load(resultpath); return s,r,evaluate(s,r,ROOT)
 s,r,v=state()
 if a.check or a.next:
  if a.next:
   q=ready(s,r,v); print(q[0]['id'] if q else 'NO_READY_GATE'); return 0 if q else 1
  for i,ok in v.items(): print(f'{i}: {"VERIFIED" if ok else r["results"].get(i,{}).get("status","UNVERIFIED")+" / not verified"}')
  return 0 if v[s['targets'][a.target]] else 1
 if not 0<a.minutes<=480 or not 1<=a.iterations<=30: p.error('bounded limits: minutes (0,480], iterations 1..30')
 if not shutil.which('claude'): raise SystemExit('Claude CLI missing. Install/sign in, review --help.')
 if not (ROOT/'.git').exists(): raise SystemExit('Run only inside Git checkout.')
 deadline=time.monotonic()+a.minutes*60; runs=H/'runs'/time.strftime('%Y%m%d-%H%M%S'); runs.mkdir(parents=True,exist_ok=False)
 prompt=(H/'prompts/MASTER.md').read_text(); previous=fingerprint(); stagnation=0
 for i in range(1,a.iterations+1):
  if time.monotonic()>=deadline: break
  s,r,v=state()
  if v[s['targets'][a.target]]: print('Target checks pass:',a.target); return 0
  q=ready(s,r,v)
  if not q: print('No unblocked gate; inspect external blockers.'); break
  remaining=int(deadline-time.monotonic()); log=runs/f'iteration-{i:02}.log'
  msg=prompt+f'\n\nBounded iteration {i}; candidate gate {q[0]["id"]}; remaining wall-clock budget {remaining}s. Work one tractable milestone, persist results and handoff before exit. Do not start a job that exceeds remaining time. No nested external loops.'
  cmd=['claude','-p',msg,'--agent','embr-lead','--model',a.model,'--effort',a.effort,'--permission-mode',a.mode]
  print(f'Iteration {i}, next {q[0]["id"]}, log {log}',flush=True)
  with log.open('w') as f:
   proc=subprocess.Popen(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
   try: code=proc.wait(timeout=max(1,remaining))
   except (subprocess.TimeoutExpired,KeyboardInterrupt):
    try: os.killpg(proc.pid,signal.SIGTERM); proc.wait(timeout=5)
    except subprocess.TimeoutExpired: os.killpg(proc.pid,signal.SIGKILL); proc.wait()
    except ProcessLookupError: pass
    print('Budget/interruption reached; inspect log and any partial changes. Detached child jobs may need cleanup.'); return 2
  if code!=0: print('Claude exited nonzero; inspect log (permissions/quota/auth may be cause).'); return 2
  if digest(specpath)!=original or digest(Path(__file__))!=runnerhash: print('Protected gate contract/runner changed; stopping for review.'); return 2
  now=fingerprint(); stagnation=stagnation+1 if now==previous else 0; previous=now
  if stagnation>=2: print('No detected progress for two iterations; stopping.'); break
 s,r,v=state(); print('Verified:',sum(v.values()),'/',len(v),'Demo:',v[s['targets']['demo']],'Full:',v[s['targets']['full']]); print('Logs:',runs)
 return 0 if v[s['targets'][a.target]] else 1
if __name__=='__main__': sys.exit(main())

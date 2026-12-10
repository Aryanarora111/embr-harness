#!/usr/bin/env python3
"""Copy only absent or byte-identical files. Never overwrite local work."""
import argparse, shutil
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('--repo',required=True); p.add_argument('--apply',action='store_true'); a=p.parse_args()
src=Path(__file__).resolve().parent; dst=Path(a.repo).expanduser().resolve()
if not dst.is_dir() or not (dst/'.git').exists(): raise SystemExit('Choose an existing Git repository root.')
if dst==src or src in dst.parents: raise SystemExit('Install outside kit directory.')
files=[x for x in src.rglob('*') if x.is_file() and x.name not in {'install_kit.py','README_START_HERE.md'} and '__pycache__' not in x.parts]
new=[]; conflict=[]; identical=[]
for f in files:
 rel=f.relative_to(src); target=dst/rel
 if any(p.is_symlink() for p in [target,*target.parents] if p!=dst and dst in p.parents): conflict.append(str(rel)+' (symlink)'); continue
 if target.exists():
  if target.is_file() and target.read_bytes()==f.read_bytes(): identical.append(rel)
  elif str(rel)=='CLAUDE.md': print('KEEP existing CLAUDE.md; manually add pointer to embr_harness/CONSTITUTION.md after review.')
  else: conflict.append(str(rel))
 else: new.append((f,target))
print(f'{len(new)} new files, {len(identical)} identical, {len(conflict)} conflicts')
for x in conflict: print('CONFLICT:',x)
if conflict: raise SystemExit('No files copied. Resolve conflicts or use separate checkout.')
if a.apply:
 for f,t in new:
  t.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(f,t)
 print('Installed without overwriting. Review git diff/status.')
else: print('Dry run; repeat with --apply after review.')

#!/usr/bin/env python3
"""Stage two content-addressed final INPUT drafts only. Never activate or publish."""
import argparse,io,json,tempfile,zipfile
from pathlib import Path
import public_stage as ps
import resume_http as net
from public_stage import need,sha,J,read_json
PLAN='3f803cee4a0f4ffb3e7d965486812770f766274f45088208cadc858882474e59'
SOURCE='f0867ae4ccb07a3d839f0cf065c835de3a5291ed'
COMPACT_ID=18387854588;COMPACT_SHA='2e9ddb2e0d5aa777db5e460331033304bd4992d8525a2713a044dd795ff87519'
ALIAS_ID=18388666263;ALIAS_SHA='787699fcde4d02778358f3df99f4dd5c586053ae44e5c1fb0868eb43d90c7851'
def fetch(id,h,size,w):
 f=w/(h+'.zip');ps.gh(['api',ps.API+'/actions/artifacts/'+str(id)+'/zip'],f);need(f.stat().st_size==size and ps.fh(f)==h,'Exact artifact extent and digest');return f
def stage(kind):
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);net.diagnostic();compact=fetch(COMPACT_ID,COMPACT_SHA,7296993,w)
  with zipfile.ZipFile(compact) as z:
   planraw=z.read('publication-plan.json');need(sha(planraw)==PLAN,'Exact final split plan');plan=read_json(planraw)
   need(plan['format']=='warder-night-split-publication-plan-v1' and len(plan['retags'])==32 and len(plan['legacy_assets'])==19,'Exact planned release extent')
  out=w/'out';out.mkdir()
  if kind=='manifest':
   tag='warder-night-release-input-'+PLAN[:16];compact.rename(out/compact.name)
  else:
   tag=plan['legacy_tag'];need(tag=='picons-data-608e541d5b608dc5','Legacy alias tag')
   alias=fetch(ALIAS_ID,ALIAS_SHA,303403769,w)
   with zipfile.ZipFile(alias) as z:
    need(set(n for n in z.namelist() if n.startswith('legacy-assets/') and n.endswith('.zip'))=={'legacy-assets/'+h+'.zip' for h in plan['legacy_assets']},'Wrong exact alias inventory')
    for h,p in plan['legacy_assets'].items():
     raw=z.read('legacy-assets/'+h+'.zip');need(len(raw)==p['bytes'] and sha(raw)==h,'Wrong legacy alias bytes');(out/(h+'.zip')).write_bytes(raw)
  marker={'reviewed_source':SOURCE}
  r=net.draft(tag,marker,'Warder final verified '+kind+' input','Exact plan '+PLAN+'; draft only, no catalogue activation.')
  a=ps.inv(r['id']);files={p.name:p for p in out.iterdir()}
  need(set(a)<=set(files),'Unexpected draft assets')
  for n,x in a.items():need(net.asset_exact(x,files[n]),'Existing candidate differs; no overwrite')
  for n,p in sorted(files.items()):
   if n not in a:net.upload_file(r,p,ps.inv)
  a=ps.inv(r['id']);need(set(a)==set(files) and all(net.asset_exact(x,files[n]) for n,x in a.items()),'Exact staged input inventory')
  q=net.api(ps.API+'/releases/'+str(r['id']));need(q['draft'] and q['prerelease'] and q['tag_name']==tag and q['target_commitish']==SOURCE,'Draft state differs')
  print('NIGHT_PUBLISH_STAGE',kind,r['id'],tag,len(files),sum(p.stat().st_size for p in files.values()),PLAN,flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('kind',choices=('manifest','alias'));stage(p.parse_args().kind)

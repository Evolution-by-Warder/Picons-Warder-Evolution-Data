#!/usr/bin/env python3
"""New OLED source candidates and exact unbound gallery pages, never activate.
The current signed station source inventory is authoritative for NEW OLED.
Legacy 96x64 archive membership is NOT asserted or replaced.
"""
from pathlib import Path
import argparse,hashlib,io,json,os,shutil,subprocess,sys,tempfile,zipfile
from public_stage import (STYLES, input_files,read_json,need,sha,fh,J,target,upload)
from native_stage import gate
from ancillary_stage import stage,signed_doc
from prepare_source import RAW
HERE=Path(__file__).resolve().parent
GALLERY_SHA='ed08bf2383e1dfb05286063bb27f5e603ee13e88b9d1eaebfd29ad953d650471'
def prepare(w,root,scope):
 for name in ('render.py','prepare_source.py','produce_style.py','produce_oled.py','active_source_alias_rebind.py','mbc-masr-comedy-20270101.json','active_source_additions.py','sabhah-20270101.json','active_german_rebind.py','german-source-ledger.json'):
  shutil.copyfile(HERE/name,root/name if name=='render.py' else root/'release'/name)
 shutil.copyfile(HERE/'delta_layer.py',root/'recipe'/'delta_layer.py')
 env=os.environ.copy();env.pop('GH_TOKEN',None);env.pop('GITHUB_TOKEN',None)
 subprocess.run([sys.executable,'-EsB',str(root/'release/prepare_source.py'),'--scope',str(root/'release/scope.json')],cwd=w,env=env,check=True);return env
def main():
 p=argparse.ArgumentParser();p.add_argument('--style',choices=tuple(STYLES)+('gallery',),required=True);p.add_argument('--marker',type=Path,required=True);a=p.parse_args();m=read_json(a.marker.read_bytes());gate(m,a.marker,'.warder-night-oled-gallery/approve.json','warder-night-oled-gallery-owner-v1');sm={k:m[k] for k in ('input_release_id','input_tag','manifest_sha256','scope_sha256')};sm['reviewed_source']=m['capsule_source']
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=input_files(sm,w);env=prepare(w,root,scope);out=w/'output'
  if a.style=='gallery':
   # Both signed historic gallery sources are independently validated. Only
   # exact current refs and genuinely distinct preview artwork are selected.
   for base,n,expected in [(scope['data_base'],'current-gallery-v1.json','06fa7147ef0e27a5c8ed11307a7919e9c4ca89005208d8a557b1cf24a62cc92a'),('9bcda9009b8a8f8ce97d97e98d671712d8eec3bb','previous-recent-gallery-v1.json','76d58615effc995b54ff9409679df18058de7436c8571d59528b31121019e77c')]:
    raw,d=signed_doc(base,'recent-gallery-v1.json',expected);(w/n).write_bytes(raw)
   shutil.copyfile(HERE/'produce_gallery_night.py',w/'produce_gallery_night.py');subprocess.run([sys.executable,'-EsB',str(w/'produce_gallery_night.py')],cwd=w,env=env,check=True)
   receipt=read_json((w/'gallery-candidate/receipt.json').read_bytes());need(fh(w/'gallery-candidate/receipt.json')==GALLERY_SHA,'Exact independently rendered gallery output');out.mkdir()
   for s,v in receipt['pages'].items():
    f=w/'gallery-candidate'/(s+'.zip');need(fh(f)==v['sha256'] and f.stat().st_size==v['bytes'],'Exact page bytes');shutil.move(f,out/(v['sha256']+'.zip'))
   r=w/'gallery-candidate/receipt.json';shutil.copyfile(r,out/(GALLERY_SHA+'.receipt.json'));stage('gallery-staged','picongallery-night-'+m['scope_sha256'][:16],m,out,receipt,GALLERY_SHA)
  else:
   subprocess.run([sys.executable,'-EsB',str(root/'release/produce_oled.py'),'--style',a.style,'--out',str(out)],cwd=w,env=env,check=True)
   old=out/(a.style+'.json');receipt=read_json(old.read_bytes());need(receipt['source_ref_count']==51114 and all(p['resolution']=='96x64' for p in receipt['packages']),'Exact new OLED current inventory');style='oled-96x64-'+a.style;receipt.update(style=style,source_coverage='current-warder-reference-map-not-legacy-native',legacy_archive_coverage_verified=False,geometry='96x58 proportional card centered in 96x64 RGBA');
   for p in receipt['packages']:p['style']=style
   old.unlink();(out/(style+'.json')).write_bytes(J(receipt));q=target(style,m);upload(q,style,out,receipt,m)
if __name__=='__main__':main()

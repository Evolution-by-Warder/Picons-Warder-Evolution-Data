#!/usr/bin/env python3
"""Read-only, exact signed-input assembly of the 82 completed Warder drafts.
No publication, no release modification, no signature creation. Candidate rows only.
"""
import argparse,collections,io,json,os,re,struct,sys,tempfile,zipfile
from pathlib import Path
import public_stage as ps
from oled_gallery_stage import prepare
from PIL import Image
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from prepare_source import RAW
from public_stage import J,need,sha,read_json
HERE=Path(__file__).resolve().parent
SCOPE='608e541d5b608dc5544c7feb7006d0a4cfb5e6d10975305b1de85df35698fa33'
REF=re.compile(r'[A-Fa-f0-9]+(?:_[A-Fa-f0-9]+){9}\.png\Z')
def canonical(b):
 d=read_json(b);need(J(d)==b,'Noncanonical receipt');return d
def file_asset(a,path,limit,digest):
 need(a['state']=='uploaded' and a['digest']=='sha256:'+digest and 0<a['size']<=limit,'Wrong remote asset bounds/digest')
 ps.get(a,path,a['size'],digest);return path.read_bytes()
def exact_asset(a,n,size,digest):
 need(n in a and a[n]['state']=='uploaded' and a[n]['size']==size and a[n]['digest']=='sha256:'+digest,'Asset differs '+n)
def template(s):
 s=s.removeprefix('oled-96x64-')
 if s.startswith('native-'):s=s.split('-')[-1]
 if s in ('black','white','transparent','mirror_glass'):return 'original-'+('mirror' if s=='mirror_glass' else s)+'.png'
 return s.replace('glass_mirror_glass_','glass_mirror_').replace('_','-')+'.png'
def verify_channel(rec,spec,a,w,original):
 kind=spec['kind'];s=spec['style'];need(rec['style']==s and rec['source_ref_count']==spec['mappings'],'Wrong channel receipt')
 need(rec['master_template_sha256']==original.M['templates'][template(s)],'Wrong master template')
 res='220x132' if kind=='station' else '96x64' if kind=='oled' else s.split('-')[1]
 if kind=='oled':need(rec['legacy_archive_coverage_verified'] is False,'OLED legacy scope')
 b=rec['index_bundle'];zname=b['sha256']+'.picon-index.zip';exact_asset(a,zname,b['bytes'],b['sha256']);raw=file_asset(a[zname],w/'index.zip',32*1024**2,b['sha256'])
 expected={zname};seen=collections.defaultdict(dict);parts=collections.defaultdict(list);indexnames=set();rows=[]
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  need(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),'Invalid index archive')
  for p in rec['packages']:
   sel=p['selector_id'];need(p['style']==s and p['resolution']==res and sel in original.mem,'Wrong style, resolution or selector')
   n=p['sha256']+'.zip';need(n not in expected,'Duplicate package');expected.add(n);exact_asset(a,n,p['bytes'],p['sha256'])
   ix=p['index'];n=ix['sha256']+'.json';indexnames.add(n);b=z.read(n);need(len(b)==ix['bytes'] and sha(b)==ix['sha256'],'Index digest');idx=canonical(b)
   need(len(idx)==p['png_count'] and all(REF.fullmatch(k) and not k.startswith('4115_') and ps.HEX.fullmatch(v) for k,v in idx.items()) and not set(seen[sel])&set(idx),'Bad or duplicate service reference')
   seen[sel].update(idx);parts[sel].append(p);rows.append(dict(p,release_id=spec['id'],release_tag=spec['tag']))
   if kind in ('station','oled'):
    need(p['source_index_sha256']==sha(J({n:original.groups[k]['source'] for n,k in original.mem[sel].items()})),'Source index differs')
  need(set(z.namelist())==indexnames,'Unexpected index records')
 for sel,p in parts.items():need({x['part_index'] for x in p}==set(range(len(p))) and all(x['part_count']==len(p) for x in p),'Nonconsecutive package parts')
 need(sum(map(len,seen.values()))==spec['mappings'],'Total coverage mismatch')
 if kind in ('station','oled'):
  need(set(seen)==set(original.mem) and all(set(seen[k])==set(original.mem[k]) for k in seen),'Exact membership differs')
 else:
  need({k:len(v) for k,v in seen.items()}==rec['native_source_counts'] and rec['source_ref_count']==sum(rec['native_source_counts'].values()) and len(rec.get('held_prior_native_members',[]))==spec['held'],'Native evidence count differs');need(all(seen[h['selector']][h['ref']]==h['sha256'] for h in rec.get('held_prior_native_members',[])),'Held prior native bytes changed')
 return expected,rows,seen
def verify_other(r,spec,a,w,scope,v3):
 k=spec['kind'];expected=set()
 if k in ('aux','weather','dab'):
  need(r.get('master_manifest_sha256',r.get('master_sha256'))==scope['master_manifest_sha256'],'Wrong approved ancillary master')
  if k in ('aux','weather'):need(r['approval_receipt_sha256']==SCOPE,'Wrong auxiliary scope')
  groups=collections.defaultdict(set);names={}
  wanted={'piconCam':48,'piconSat':269,'piconProv':1494} if k=='aux' else {'weather-static':48,'weather-animated':833} if k=='weather' else {'dab':426}
  for p in r['packages']:
   group=p.get('group','dab');s=p['style'].replace('-','_')
   if s.startswith('original_'):s=s.removeprefix('original_')
   if s=='mirror':s='mirror_glass'
   if s.startswith('glass_mirror_') and not s.startswith('glass_mirror_glass_'):s=s.replace('glass_mirror_','glass_mirror_glass_',1)
   need(group in wanted and s in ps.STYLES and s not in groups[group],'Wrong ancillary selector/style')
   groups[group].add(s);idx=p['files'];need(len(idx)==wanted[group]==p['png_count'] and all(ps.HEX.fullmatch(x) for x in idx.values()),'Wrong ancillary inventory')
   need(group not in names or names[group]==set(idx),'Ancillary membership differs between styles');names[group]=set(idx)
   if k=='dab':need(set(idx)==set(v3['dab']['transparent']['files']),'DAB identity differs')
   else:need(sha(json.dumps(idx,sort_keys=True,separators=(',',':')).encode())==p['index_sha256'],'Ancillary file index digest differs')
   n=p['sha256']+'.zip';need(n not in expected,'Duplicate ancillary package');expected.add(n);exact_asset(a,n,p['bytes'],p['sha256'])
  need(set(groups)==set(wanted) and all(s==set(ps.STYLES) for s in groups.values()),'Missing ancillary variant')
  need(sum(p['png_count'] for p in r['packages'])==spec['mappings'],'Wrong ancillary total')
 else:
  need(r['master_sha256']==scope['master_manifest_sha256'] and len(r['items'])==8 and len({x['name'] for x in r['items']})==8 and set(r['pages'])==set(ps.STYLES),'Wrong gallery scope')
  for s,p in r['pages'].items():
   n=p['sha256']+'.zip';expected.add(n);exact_asset(a,n,p['bytes'],p['sha256']);b=file_asset(a[n],w/'page.zip',384*1024,p['sha256'])
   with zipfile.ZipFile(io.BytesIO(b)) as z:
    need(z.namelist()==[str(i)+'.png' for i in range(8)] and z.testzip() is None,'Wrong gallery page members')
    for i,x in enumerate(r['items']):
     b=z.read(str(i)+'.png');v=x['variants'][s];need(sha(b)==v['sha256'] and len(b)==v['bytes'] and Image.open(io.BytesIO(b)).size==(140,84),'Gallery page image differs')
 return expected
def range_rows(gallery,base,w):
 rows=[]
 for item in gallery['items']:
  sel,name=item['selector'],item['name'];v={}
  for style in ('black','white','mirror_glass'):
   spec,pkgs,seen,a=base[style];need(name in seen[sel],'Missing exact gallery reference');digest=seen[sel][name]
   # Look up the exact package index; at most a few 120/240 MiB ZIPs, not entire collection.
   # The index-to-part mapping was retained by verify_channel.
   candidates=[p for p in pkgs if p['selector_id']==sel and name in p['_index_names']]
   need(len(candidates)==1,'Ambiguous gallery package');p=candidates[0];n=p['sha256']+'.zip';asset=a[n]
   f=w/(p['sha256']+'.zip')
   if not f.exists():ps.get(asset,f,asset['size'],p['sha256'])
   with zipfile.ZipFile(f) as z, f.open('rb') as raw:
    info=z.getinfo(name);b=z.read(name);need(sha(b)==digest and Image.open(io.BytesIO(b)).size==(220,132),'Gallery original PNG differs');raw.seek(info.header_offset);h=raw.read(30);need(h[:4]==b'PK\x03\x04' and not info.flag_bits&1,'Invalid ZIP local header');fn,ex=struct.unpack_from('<HH',h,26);start=info.header_offset+30+fn+ex
    v[style]={'name':name,'method':info.compress_type,'png_bytes':len(b),'png_sha256':digest,'zip_sha256':p['sha256'],'zip_bytes':p['bytes'],'start':start,'length':info.compress_size}
  rows.append({'selector':sel,'name':name,'variants':v})
 return rows
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);args=ap.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
 d=read_json((HERE/'assembly-input.json').read_bytes());need(d['format']=='warder-night-assembly-input-v1' and d['scope_sha256']==SCOPE and len(d['outputs'])==82 and len({x['id'] for x in d['outputs']})==82,'Exact assembly input')
 expected={(k,s if k=='station' else 'oled-96x64-'+s) for k in ('station','oled') for s in ps.STYLES}|{('native','native-'+r+'-'+f) for r in ('50x30','400x240') for f in ('black','white','transparent')}|{(k,k) for k in ('aux','weather','dab','gallery')}
 need({(x['kind'],x['style']) for x in d['outputs']}==expected,'Exact complete family matrix')
 marker={k:d[k] for k in ('scope_sha256','input_release_id','input_tag','manifest_sha256')};marker['reviewed_source']=d['capsule_source']
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=ps.input_files(marker,w);prepare(w,root,scope)
  os.chdir(w);sys.path.insert(0,str(root/'release'));import produce_style as original
  raw=(w/'v3.json').read_bytes();sig=(w/'v3.json.sig').read_bytes();need(sha(raw)==scope['baseline_v3_sha256'],'V3 pin');Ed25519PublicKey.from_public_bytes(ps.PUB).verify(sig,raw);v3=read_json(raw)
  records={};base={};gallery=None
  for spec in d['outputs']:
   k,s=spec['kind'],spec['style'];r=ps.api(ps.API+'/releases/'+str(spec['id']));need(r['draft'] and r['prerelease'] and r['tag_name']==spec['tag'] and r['target_commitish']==spec['target'],'Wrong exact draft')
   a=ps.inv(spec['id']);need(len(a)==spec['count'],'Wrong exact asset count')
   n=spec['sha']+'.receipt.json';b=file_asset(a[n],w/'receipt.json',16*1024**2,spec['sha']);rec=canonical(b)
   if k in ('station','oled','native'):
    assets,rows,seen=verify_channel(rec,spec,a,w,original)
    if k=='station' and s in ('black','white','mirror_glass'):
     # Reuse the already verified per-part index bytes to bind range rows.
     with zipfile.ZipFile(w/'index.zip') as ix:
      for p in rows:p['_index_names']=set(read_json(ix.read(p['index']['sha256']+'.json')))
     base[s]=(spec,rows,seen,a)
    clean=[{k:v for k,v in p.items() if k!='_index_names'} for p in rows]
    record={'packages':clean,'index_bundle':rec['index_bundle'],'held_prior_native_members':rec.get('held_prior_native_members',[]),'receipt_bytes':len(b)}
   else:
    assets=verify_other(rec,spec,a,w,scope,v3);record=rec
    if k=='gallery':gallery=rec
   assets.add(n);need(set(a)==assets,'Unexpected or missing draft asset')
   records[k+':'+s]={'source':spec,'record':record};print('ASSEMBLED',k,s,spec['id'],spec['mappings'],flush=True)
  need(gallery is not None and set(base)=={'black','white','mirror_glass'},'Missing gallery source')
  ranges=range_rows(gallery,base,w);need(len(ranges)==8,'Missing gallery ranges')
  result={'format':'warder-night-assembled-candidate-v1','scope_sha256':SCOPE,'master_manifest_sha256':scope['master_manifest_sha256'],'baseline_v3_sha256':scope['baseline_v3_sha256'],'records':records,'gallery_v1_rows':ranges}
  payload=J(result);(out/'assembly.json').write_bytes(payload);print('ASSEMBLY_READY',sha(payload),len(records),len(ranges),len(payload),flush=True)
if __name__=='__main__':main()

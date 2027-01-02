#!/usr/bin/env python3
"""Per-style Warder master generation; exact original source, bounded archives.
No deployment or publication. Each invocation writes one independently verified style.
"""
from pathlib import Path
import argparse,collections,hashlib,io,json,sys,tempfile,zipfile
from PIL import Image
W=Path('picon-new-style-bulk');P=W/'master-generation';T=W/'warder-master-geometry/templates'
sys.path.insert(0,str(W.resolve()));import render as R
J=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def style_id(n):
 a=n.replace('-','_')
 if a.startswith('original_'):a=a.removeprefix('original_')
 if a=='mirror':return 'mirror_glass'
 if a.startswith('glass_mirror_'):return a.replace('glass_mirror_','glass_mirror_glass_',1)
 return a
masters={style_id(p.stem):p for p in T.glob('*.png')};assert len(masters)==36
M=json.loads((T.parent/'manifest.json').read_text())
for p in masters.values():assert R.sha(p.read_bytes())==M['templates'][p.name]
groups=json.loads((W/'render-groups.json').read_text());mem=json.loads((W/'render-membership.json').read_text())
scope=json.loads((W/'release'/'scope.json').read_bytes())
def need(ok,msg):
 if not ok:raise ValueError(msg)
need(R.sha((T.parent/'manifest.json').read_bytes())==scope['master_manifest_sha256'],'Master manifest mismatch')
need(R.sha(J(groups))==scope['group_map_sha256'],'Base group membership pin differs')
need(R.sha(J(mem))==scope['membership_sha256'],'Base selector membership pin differs')
need(len(mem)==64 and sum(map(len,mem.values()))==51193,'Unexpected pre-separation count')
need(set(groups)=={k for refs in mem.values() for k in refs.values()},'Base group coverage differs')
a=scope['al24_alias'];need(a['ref'] not in mem[a['selector']] and a['donor_ref'] in mem[a['donor_selector']],'Exact AL24 alias differs')
mem[a['selector']][a['ref']]=mem[a['donor_selector']][a['donor_ref']]
need(sum(map(len,mem.values()))==51194,'Unexpected alias count')
a=scope['amc_alias'];need(a['ref'] not in mem[a['selector']] and a['donor_ref'] in mem[a['donor_selector']],'Exact AMC alias differs');mem[a['selector']][a['ref']]=mem[a['donor_selector']][a['donor_ref']]
# Separate only the exact 81 DAB 4115 duplicates already in signed DAB data.
raw=Path('v3.json').read_bytes();need(R.sha(raw)==scope['baseline_v3_sha256'],'Signed V3 pin differs')
dab=set(json.loads(raw)['dab']['transparent']['files']);duplicates=[{'selector':s,'ref':n} for s,r in sorted(mem.items()) for n in sorted(r) if n.startswith('4115_')]
need(len(dab)==426 and len(duplicates)==81 and all(d['ref'] in dab for d in duplicates),'Exact DAB membership differs')
need(duplicates==scope['dab_duplicate_refs'] and R.sha(J(duplicates))==scope['removed_dab_sha256'],'DAB separation approval differs')
for d in duplicates:del mem[d['selector']][d['ref']]
need(len(mem)==64 and sum(map(len,mem.values()))==51114 and R.sha(J(mem))==scope['final_membership_sha256'],'Final channel inventory differs')
need({k for refs in mem.values() for k in refs.values()}<=set(groups),'Unknown final group')
# Apply the owner-approved exact alias ledger only after the signed prior
# group and final membership pins have passed; immutable old capsule remains.
from active_source_alias_rebind import apply as _apply_active_mbc_alias
_mbc_ledger_raw=Path(__file__).with_name('mbc-masr-comedy-20270101.json').read_bytes()
need(R.sha(_mbc_ledger_raw)=='a160f02cd95bc862ba813fa76f226a66d26edf0e129338f5b0ccf288a4fd48d3','canonical MBC source ledger')
mem,_mbc_replay=_apply_active_mbc_alias(groups,mem,json.loads(_mbc_ledger_raw),scope['group_map_sha256'],scope['final_membership_sha256'])
print('WARDER_ACTIVE_SOURCE_ALIAS_REBIND',R.sha(J(_mbc_replay)),flush=True)
# Exact owner-approved Sabhah original bytes and additive membership after MBC.
from active_source_additions import apply as _apply_sabhah_additions
_sabhah_raw=Path(__file__).with_name('sabhah-20270101.json').read_bytes()
need(R.sha(_sabhah_raw)=='443651059604056dba7e816c4709c32b7e2fe8490da4c80d82aef211eace2338','canonical Sabhah source ledger')
groups,mem,_sabhah_replay=_apply_sabhah_additions(groups,mem,json.loads(_sabhah_raw),_mbc_replay,R.R)
print('WARDER_ACTIVE_SOURCE_ADDITIONS',R.sha(J(_sabhah_replay)),flush=True)
# Exact owner-approved German station art after immutable membership checks.
import active_german_rebind as _german
_german_raw=Path(__file__).with_name('german-source-ledger.json').read_bytes()
need(R.sha(_german_raw)=='d62f6225d8fd49016e88e0ff6b3ae85db13dd2f9e7396a7d8961c1673088a8b0','canonical German source ledger')
_german_ledger=json.loads(_german_raw)
groups,mem,_german_replay=_german.apply(groups,mem,_german_ledger,_sabhah_replay,R.R)
print('WARDER_ACTIVE_GERMAN_REBIND',R.sha(J(_german_replay)),flush=True)
STYLES=tuple(scope['styles'])

def full_png_for(g,style,base,z):
 rawbytes=(R.R/(g['source']+'.png')).read_bytes();assert R.sha(rawbytes)==g['source']
 raw=Image.open(io.BytesIO(rawbytes)).convert('RGBA');assert raw.size==(220,132)
 if style=='transparent':return rawbytes
 film=style.startswith('freeze_frame_');ice=style.startswith('ice_');mirror='mirror' in style
 if mirror:
  art,up=R.logo_for(raw,rawbytes,'mirror_glass',g['layers']['mirror_glass'],z)
  layer=R.reflection(art,164 if film else 182 if ice else 192,up)
 else:
  limit=(164,98) if film else (182,93) if ice else (192,104)
  if 'transparent' in style:layer=R.center(raw,limit)
  else:
   fam='white' if 'white' in style else 'black';art,up=R.logo_for(raw,rawbytes,fam,g['layers'][fam],z);layer=R.center(art,limit,up)
 im=Image.alpha_composite(base,layer)
 if 'transparent' not in style:im.putalpha(base.getchannel('A'))
 return R.encoded(im)
def png_for(g,style,base,z):
 station=_german.bysource(g,_german_ledger)
 if station is not None:return _german.build(station,'96x64',style,base,_german_ledger)
 # Render from the exact raw logo and canonical master in memory, then fit
 # the complete card at its original aspect ratio inside the OLED canvas.
 raw=full_png_for(g,style,base,z);im=Image.open(io.BytesIO(raw)).convert('RGBA');im.thumbnail((96,64),Image.Resampling.LANCZOS);need(im.size==(96,58),'Proportional OLED fit differs');canvas=Image.new('RGBA',(96,64));canvas.alpha_composite(im,(0,3));return R.encoded(canvas)
def info(n):
 i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.external_attr=0o100644<<16;return i
def produce(style,out,selection=None):
 base=Image.open(masters[style]).convert('RGBA')
 need(style in STYLES,'Unapproved night style')
 out.mkdir(parents=True,exist_ok=True)
 cap=(240 if 'mirror' in style else 120)*1024*1024
 packages=[];indexes={}
 with tempfile.TemporaryDirectory(dir=out) as td,zipfile.ZipFile(R.transport) as z:
  cache=Path(td)
  for sel,refs in sorted((selection or mem).items()):
   source_index=R.sha(J({n:groups[k]['source'] for n,k in refs.items()}));part=0;rows={};total=0
   path=out/'part.tmp';q=zipfile.ZipFile(path,'w',zipfile.ZIP_STORED);parts=[]
   def finish():
    nonlocal q,rows,total,part
    q.close();size=path.stat().st_size;assert 0<size<=cap
    h=hashlib.file_digest(path.open('rb'),'sha256').hexdigest();dest=out/(h+'.zip');path.replace(dest)
    with zipfile.ZipFile(dest) as zz:
     assert zz.testzip() is None and set(zz.namelist())==set(rows)
     for n,hh in rows.items():
      b=zz.read(n);assert R.sha(b)==hh and Image.open(io.BytesIO(b)).size==(96,64)
    d=J(rows);ih=R.sha(d);indexes[ih]=d
    parts.append({'selector_id':sel,'style':style,'resolution':'96x64','part_index':part,'sha256':h,'bytes':size,'png_count':len(rows),'index':{'sha256':ih,'bytes':len(d)},'source_index_sha256':source_index});part+=1;rows={};total=0
   for n,k in sorted(refs.items()):
    x=cache/(k+'.png')
    if not x.exists():x.write_bytes(png_for(groups[k],style,base,z))
    b=x.read_bytes();projected=len(b)+2*len(n)+200
    if rows and total+projected>cap:
     finish();q=zipfile.ZipFile(path,'w',zipfile.ZIP_STORED)
    q.writestr(info(n),b);rows[n]=R.sha(b);total+=projected
   if rows:finish()
   else:q.close();path.unlink()
   assert sum(x['png_count'] for x in parts)==len(refs)
   for x in parts:x['part_count']=len(parts)
   packages+=parts
   print(style,sel,len(refs),len(parts),flush=True)
 with zipfile.ZipFile(out/'indices.tmp','w',zipfile.ZIP_STORED) as z:
  for h,b in sorted(indexes.items()):z.writestr(info(h+'.json'),b)
 b=out/'indices.tmp';digest=hashlib.file_digest(b.open('rb'),'sha256').hexdigest()
 receipt={'style':style,'master_template_sha256':M['templates'][masters[style].name],'source_ref_count':sum(x['png_count'] for x in packages),'packages':packages,'index_bundle':{'sha256':digest,'bytes':b.stat().st_size}}
 b.replace(out/(digest+'.picon-index.zip'));(out/(style+'.json')).write_bytes(J(receipt));return receipt
def verify_receipt(style,out,selection=None):
 """Independent readback: exact PNG members, source coverage and all archive/index digests."""
 chosen=selection or mem
 receipt=json.loads((out/(style+'.json')).read_bytes());need(receipt['style']==style,'Wrong style receipt')
 need(receipt['master_template_sha256']==M['templates'][masters[style].name],'Wrong template receipt')
 need(receipt['source_ref_count']==sum(map(len,chosen.values())),'Wrong reference count')
 packages=receipt['packages'];bundle=receipt['index_bundle'];p=out/(bundle['sha256']+'.picon-index.zip')
 def fh(x):return hashlib.file_digest(x.open('rb'),'sha256').hexdigest()
 need(p.stat().st_size==bundle['bytes'] and fh(p)==bundle['sha256'],'Wrong index archive receipt')
 bysel=collections.defaultdict(list);index_names=set();output_names={p.name,style+'.json'}
 with zipfile.ZipFile(p) as ix:
  need(ix.testzip() is None and len(ix.namelist())==len(set(ix.namelist())),'Invalid index archive')
  for pkg in packages:
   s=pkg['selector_id'];need(s in chosen and pkg['style']==style and pkg['resolution']=='96x64','Wrong package selector/style')
   source_hash=R.sha(J({n:groups[k]['source'] for n,k in chosen[s].items()}));need(pkg['source_index_sha256']==source_hash,'Wrong source index binding')
   a=out/(pkg['sha256']+'.zip');output_names.add(a.name)
   cap=(240 if 'mirror' in style else 120)*1024*1024
   need(0<a.stat().st_size<=cap and a.stat().st_size==pkg['bytes'] and fh(a)==pkg['sha256'],'Wrong package archive digest/size')
   ii=pkg['index'];n=ii['sha256']+'.json';index_names.add(n);b=ix.read(n)
   need(len(b)==ii['bytes'] and R.sha(b)==ii['sha256'],'Wrong exact package index')
   expected=json.loads(b);need(len(expected)==pkg['png_count'] and set(expected)<=set(chosen[s]),'Wrong package members')
   with zipfile.ZipFile(a) as zz:
    need(zz.testzip() is None and len(zz.namelist())==len(expected) and set(zz.namelist())==set(expected),'Wrong ZIP inventory')
    for key,h in expected.items():
     raw=zz.read(key);img=Image.open(io.BytesIO(raw));img.load()
     need(R.sha(raw)==h and img.format=='PNG' and img.size==(96,64),'Wrong exact PNG readback')
   bysel[s].append((pkg,expected))
  need(set(ix.namelist())==index_names,'Unexpected index bundle entries')
 need(set(bysel)==set(chosen),'Incomplete selector coverage')
 for s,parts in bysel.items():
  parts=sorted(parts,key=lambda x:x[0]['part_index']);seen=set()
  for i,(pkg,expected) in enumerate(parts):
   need(pkg['part_index']==i and pkg['part_count']==len(parts) and not seen&set(expected),'Invalid archive part overlap/order')
   seen.update(expected)
  need(seen==set(chosen[s]),'Incomplete exact selector membership')
 need({p.name for p in out.iterdir() if p.is_file()}==output_names,'Unexpected output artifacts')
 print('VERIFIED',style,len(packages),receipt['source_ref_count'],flush=True)
 return receipt

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--style',choices=STYLES,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 produce(a.style,a.out);verify_receipt(a.style,a.out)

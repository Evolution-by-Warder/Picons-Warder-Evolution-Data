#!/usr/bin/env python3
"""Public-data-only generic deterministic compositor. No source classification/key."""
import argparse,hashlib,io,json,os,re,tempfile,zipfile
from pathlib import Path
from PIL import Image
FAMS=('black','white','mirror_glass')
COLORS=('diamond','emerald','gold','ruby','sapphire','silver')
HEX=re.compile(r'[a-f0-9]{64}\Z')
REF=re.compile(r'[A-F0-9]+(?:_[A-F0-9]+){9}\.png\Z')
SIZE=(220,132)
MAX_INPUT=512*1024
MAX_BUNDLE=128*1024*1024
MAX_INDEX=8*1024*1024
MAX_MANIFEST=4*1024*1024
MAX_OUTPUT=512*1024
# Conservative margin leaves room for ZIP central directory.
PART_LIMIT={'black':120*1024*1024,'white':120*1024*1024,'mirror_glass':240*1024*1024}

def sha(data):return hashlib.sha256(data).hexdigest()
def pairs(values):
 out={}
 for k,v in values:
  if k in out:raise ValueError('duplicate key')
  out[k]=v
 return out
def obj(path,record,limit):
 if not HEX.fullmatch(record.get('sha256','')) or type(record.get('bytes')) is not int or not 0<record['bytes']<=limit:raise ValueError('object bounds')
 if path.is_symlink() or path.stat().st_size!=record['bytes']:raise ValueError('object path/size')
 data=path.read_bytes()
 if sha(data)!=record['sha256']:raise ValueError('object digest')
 return data
def image(raw):
 if not 0<len(raw)<=MAX_INPUT:raise ValueError('image size')
 with Image.open(io.BytesIO(raw)) as im:
  if im.format!='PNG' or im.size!=SIZE or getattr(im,'is_animated',False):raise ValueError('image format')
  return im.convert('RGBA')
def png(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=6);v=b.getvalue()
 if len(v)>MAX_OUTPUT:raise ValueError('PNG output exceeds bound')
 return v
def render(frame,layer,family):
 out=Image.alpha_composite(frame,layer)
 if family=='mirror_glass':out.putalpha(frame.getchannel('A'))
 return png(out)
def jsonbytes(val):return json.dumps(val,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def write_once(path,data):
 if path.exists():
  if path.read_bytes()!=data:raise ValueError('existing content differs')
  return
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as t:
  n=t.name;t.write(data);t.flush();os.fsync(t.fileno())
 os.replace(n,path)
def finish_part(out,selector,style,index,part,members):
 path=out/('part-%04d.tmp'%part)
 if path.exists():raise ValueError('stale part')
 files={}
 with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_STORED) as z:
  for name,raw in members:
   if not REF.fullmatch(name) or name in files:raise ValueError('invalid member identity')
   info=zipfile.ZipInfo(name,(1980,1,1,0,0,0));info.external_attr=0o100644<<16
   z.writestr(info,raw);files[name]=sha(raw)
 h=hashlib.file_digest(path.open('rb'),'sha256').hexdigest();size=path.stat().st_size
 if size>PART_LIMIT[style.removeprefix('glass_').rsplit('_',1)[0]]:raise ValueError('archive exceeds part cap')
 dest=out/(h+'.zip')
 if dest.exists():
  if hashlib.file_digest(dest.open('rb'),'sha256').hexdigest()!=h:raise ValueError('output digest differs')
  path.unlink()
 else:path.rename(dest)
 # independently read the exact ZIP and every PNG after writing
 with zipfile.ZipFile(dest) as z:
  if z.testzip() is not None or len(z.infolist())!=len(files):raise ValueError('ZIP inventory/CRC')
  for member in z.infolist():
   if member.filename not in files:raise ValueError('unknown output member')
   raw=z.read(member);assert sha(raw)==files[member.filename] and image(raw).size==SIZE
 raw=jsonbytes(files);ix=sha(raw);write_once(out/(ix+'.json'),raw)
 return dict(selector_id=selector,style=style,resolution='220x132',part_index=part,sha256=h,bytes=size,png_count=len(files),index={'sha256':ix,'bytes':len(raw)},source_index_sha256=index)
def run(manifest_raw,verify_manifest,signature,objects,out,family,color,selectors=None,allow_review=False,reuse_layer=None):
 if len(manifest_raw)>MAX_MANIFEST or len(signature)!=64 or not verify_manifest(manifest_raw,signature):raise ValueError('input signature')
 doc=json.loads(manifest_raw,object_pairs_hook=pairs)
 if doc.get('format')!='warder-approved-frame-input-v1' or doc.get('resolution')!='220x132' or doc.get('algorithm')!='RGBA_ALPHA_COMPOSITE_PNG6_V1':raise ValueError('input format')
 if doc.get('state')!='APPROVED_COMPLETE' and not (allow_review and doc.get('state')=='PRIVATE_REVIEW_PARTIAL'):raise ValueError('incomplete input not production authorized')
 if not HEX.fullmatch(doc.get('catalogue_sha256','')):raise ValueError('base catalogue identity')
 if set(doc.get('frames',()))!={'glass_'+f+'_'+c for f in FAMS for c in COLORS}:raise ValueError('frame coverage')
 if doc['state']=='APPROVED_COMPLETE':
  if len(doc.get('selectors',{}))!=57 or doc.get('held_count',0)!=0 or any(set(v)!=set(FAMS) for v in doc['selectors'].values()):raise ValueError('production input coverage')
  if not HEX.fullmatch(doc.get('approval_receipt_sha256','')):raise ValueError('production input approval receipt')
 if family not in FAMS or color not in COLORS:raise ValueError('unknown family/color')
 style='glass_'+family+'_'+color
 frame_record=doc['frames'][style];frame=image(obj(objects/frame_record['sha256'],frame_record,MAX_INPUT))
 rows=doc['selectors'];requested=tuple(selectors or sorted(rows));results=[];seen=set()
 out.mkdir(parents=True,exist_ok=True)
 # Single color temporary output cache by authorized layer SHA. Contents are
 # deleted after this job, never a permanent duplicate collection.
 with tempfile.TemporaryDirectory(prefix='frame-render-cache-') as tmp:
  cache=Path(tmp);bundles={}
  for selector in requested:
   if selector in seen or not re.fullmatch(r'[A-Z0-9_-]{1,48}',selector):raise ValueError('invalid selector')
   seen.add(selector)
   ix=rows[selector][family]
   raw=obj(objects/ix['sha256'],ix,MAX_INDEX);index=json.loads(raw,object_pairs_hook=pairs)
   if len(index)!=ix['png_count'] or not index:raise ValueError('index coverage')
   part=0;members=[];size=0;selector_results=[]
   for name,record in sorted(index.items()):
    if not REF.fullmatch(name):raise ValueError('service reference')
    layer_sha=record['sha256'];bsha=record.get('bundle_sha256')
    if not HEX.fullmatch(layer_sha) or ('delta_transport' not in doc and not HEX.fullmatch(bsha or '')):raise ValueError('layer identity')
    if 'delta_transport' in doc and (reuse_layer is None or 'source_sha256' not in record or not HEX.fullmatch(record['source_sha256'])):raise ValueError('delta layer provider/source identity')
    lp=cache/layer_sha
    if not lp.exists() and reuse_layer is not None:
     candidate=reuse_layer(layer_sha)
     if candidate is not None:
      image(candidate)
      write_once(lp,candidate)
    if not lp.exists():
     if 'delta_transport' in doc:raise ValueError('exact delta layer provider failed')
     if bsha not in bundles:
      b=doc['bundles'][bsha];path=objects/bsha
      if b.get('sha256')!=bsha or type(b.get('bytes')) is not int or not 0<b['bytes']<=MAX_BUNDLE or path.is_symlink() or path.stat().st_size!=b['bytes'] or hashlib.file_digest(path.open('rb'),'sha256').hexdigest()!=bsha:raise ValueError('bundle digest/size')
      z=zipfile.ZipFile(path)
      names=z.namelist()
      if len(names)!=len(set(names)) or len(names)>20000 or any(not HEX.fullmatch(x) for x in names):raise ValueError('invalid layer bundle names')
      if any(i.file_size>MAX_INPUT or i.file_size<1 for i in z.infolist()):raise ValueError('invalid layer member bounds')
      # Verified input ZIP files stay on disk; handles cache only central-directory metadata.
      bundles[bsha]=z
     z=bundles[bsha];layer_raw=z.read(layer_sha)
     if len(layer_raw)!=record['bytes'] or sha(layer_raw)!=layer_sha:raise ValueError('layer hash/size')
     write_once(lp,render(frame,image(layer_raw),family))
    value=lp.read_bytes()
    projected=len(value)+2*len(name)+200
    if members and size+projected>PART_LIMIT[family]:
     selector_results.append(finish_part(out,selector,style,ix['sha256'],part,members));part+=1;members=[];size=0
    members.append((name,value));size+=projected
   if members:selector_results.append(finish_part(out,selector,style,ix['sha256'],part,members))
   if sum(v['png_count'] for v in selector_results)!=ix['png_count']:raise ValueError('output coverage')
   for row in selector_results:row['part_count']=len(selector_results)
   results.extend(selector_results)
  for z in bundles.values():z.close()
 result={'format':'warder-frame-output-receipt-v1','source_manifest_sha256':sha(manifest_raw),'catalogue_sha256':doc['catalogue_sha256'],'state':'REVIEW_ONLY' if doc['state']!='APPROVED_COMPLETE' else 'UNSIGNED_OUTPUT_AWAITING_OWNER_SIGNER','style':style,'packages':results}
 write_once(out/(style+'-receipt.json'),jsonbytes(result));return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--signature',type=Path,required=True);p.add_argument('--public-key',type=Path,required=True);p.add_argument('--objects',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--family',choices=FAMS,required=True);p.add_argument('--color',choices=COLORS,required=True);p.add_argument('--selector',action='append');p.add_argument('--allow-review',action='store_true');a=p.parse_args()
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
 k=Ed25519PublicKey.from_public_bytes(a.public_key.read_bytes())
 def verify(data,sig):
  try:k.verify(sig,data);return True
  except Exception:return False
 d=run(a.manifest.read_bytes(),verify,a.signature.read_bytes(),a.objects,a.out,a.family,a.color,a.selector,a.allow_review)
 print(d['style'],len(d['packages']),sum(x['png_count'] for x in d['packages']),sum(x['bytes'] for x in d['packages']))
if __name__=='__main__':main()

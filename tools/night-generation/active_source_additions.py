"""Apply owner-approved exact station additions after authenticated MBC alias correction."""
import base64,copy,hashlib,io,json
from pathlib import Path
from PIL import Image
def J(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
 if not ok:raise ValueError(msg)
def decode(row,size):
 b=base64.b64decode(row['base64'],validate=True);need(len(b)==row['bytes'] and sha(b)==row['sha256'],'source addition bytes differ')
 im=Image.open(io.BytesIO(b));im.load();need(im.format=='PNG' and im.size==size and im.convert('RGBA').getchannel('A').getbbox(),'source addition dimensions/alpha')
 return b
def apply(groups,mem,ledger,mbc_receipt,raw_dir):
 need(sha(J(mem))==mbc_receipt['new_membership_sha256'],'MBC replay must precede additions')
 sel=ledger['selector'];refs=set(ledger['sources']);need(sel=='70W' and len(refs)==2,'exact addition scope')
 before={n:groups[k]['source'] for n,k in mem[sel].items()};after=copy.deepcopy(mem);out=dict(groups)
 need(before['1_0_1_C88_20_800_DCA0000_0_0_0.png']==before['1_0_16_C88_20_800_DCA0000_0_0_0.png']==before['1_0_19_C88_20_800_DCA0000_0_0_0.png']==ledger['mbc_correct_source_sha256'],'MBC donor was reverted')
 for n,src in ledger['sources'].items():
  b=decode(src,(220,132));h=src['sha256'];g={'source':h,'layers':{x:'raw' for x in ('black','white','mirror_glass')}};k=sha(J(g))
  found={s for s,m in mem.items() if n in m};need(not found or found=={sel} and mem[sel][n]==k and groups.get(k)==g,'addition ref already has conflicting identity')
  need(k not in out or out[k]==g,'source group collision');out[k]=g;after[sel][n]=k
  f=Path(raw_dir)/(h+'.png');need(not f.exists() or f.read_bytes()==b,'original source path collision')
  if not f.exists():f.write_bytes(b)
 result={n:out[k]['source'] for n,k in after[sel].items()}
 need(set(result)-set(before)==refs-set(before) and all(result[n]==v for n,v in before.items()) and all(after[s]==m for s,m in mem.items() if s!=sel),'foreign membership changed')
 if sha(J(before))==ledger['prior_70W_source_index_sha256']:need(sha(J(result))==ledger['new_70W_source_index_sha256'],'exact approved 70W addition membership')
 return out,after,{'old_membership_sha256':sha(J(mem)),'new_membership_sha256':sha(J(after)),'old_groups_sha256':sha(J(groups)),'new_groups_sha256':sha(J(out)),'source_index_sha256':sha(J(result)),'refs':sorted(refs)}
def native(selector,res,family,ledger,master_manifest_sha256,raw,prev):
 # raw is the exact transparent native source; prev is the exact selected
 # family, captured before reconciliation/fallback/compositing. Verify both
 # independently so a conflicting previously published logo is never hidden.
 if selector!=ledger['selector'] or res!='50x30':return {}
 need(master_manifest_sha256==ledger['master_manifest_sha256'],'native50 approved master changed; regenerate from source only after review')
 selected={n:decode(v,(50,30)) for n,v in ledger['native50'][family].items()}
 transparent={n:decode(v,(50,30)) for n,v in ledger['native50']['transparent'].items()}
 need(set(selected)==set(transparent)==set(ledger['sources']),'native50 exact approved membership differs')
 for n in selected:
  need(n not in raw or raw[n]==transparent[n],'conflicting existing Sabhah native50 transparent bytes')
  need(n not in prev or prev[n]==selected[n],'conflicting existing Sabhah native50 family bytes')
 return selected

"""Canonical exact service source alias correction. Invoke only after signed source replay.
The immutable old scope is retained as lineage; the new signed generation receipt
must bind the resulting membership and current per-selector source indices.
"""
import json,hashlib,copy
def J(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x,m):
 if not x:raise ValueError(m)
def apply(groups,mem,ledger,authenticated_groups_sha,authenticated_membership_sha):
 need(sha(J(groups))==authenticated_groups_sha and sha(J(mem))==authenticated_membership_sha,'signed input map pin differs')
 sel=ledger['selector'];refs=ledger['refs'];donor=ledger['donor'];alt=ledger['alternate'];old=ledger['old_source_sha256'];good=ledger['correct_source_sha256']
 need({(s,n) for s,m in mem.items() for n in refs if n in m}=={(sel,n) for n in refs},'exact selector target membership differs')
 prior={n:groups[k]['source'] for n,k in mem[sel].items()}
 need(prior[donor]==prior[alt]==good and all(prior[n] in (old,good) for n in refs),'unknown source identity; HOLD')
 q=mem[sel][donor];out=copy.deepcopy(mem);out[sel].update({n:q for n in refs})
 new={n:groups[k]['source'] for n,k in out[sel].items()}
 need(set(prior)==set(new) and {n for n in prior if prior[n]!=new[n]}<=set(refs),'source index collateral')
 need({(s,n) for s,m in mem.items() for n,k in m.items() if out[s][n]!=k}<={(sel,n) for n in refs},'other group membership changed')
 if authenticated_membership_sha==ledger['prior_final_membership_sha256']:
  need(sha(J(prior))==ledger['prior_70W_source_index_sha256'] and sha(J(new))==ledger['corrected_70W_source_index_sha256'],'original approved source-index mismatch')
 return out,{'old_group_map_sha256':authenticated_groups_sha,'old_membership_sha256':authenticated_membership_sha,'new_membership_sha256':sha(J(out)),'old_source_index_sha256':sha(J(prior)),'new_source_index_sha256':sha(J(new)),'refs':refs,'donor_group':q}
def apply_native(raw,selector,resolution,ledger):
 if selector!=ledger['selector']:return raw
 refs=ledger['refs'];donor=ledger['donor'];alt=ledger['alternate'];p=ledger['native_transparent'][resolution]
 need(all(n in raw for n in refs+[donor,alt]),'missing exact native source; HOLD')
 b=raw[donor];need(b==raw[alt] and sha(b)==p['donor'] and all(sha(raw[n]) in (p['old'],p['donor']) for n in refs),'unknown native source identity; HOLD')
 out=dict(raw);out.update({n:b for n in refs})
 need(set(out)==set(raw) and {n for n in raw if raw[n]!=out[n]}<=set(refs),'native source collateral')
 return out

"""Try timestamp-only crosswalks; no outcomes or activity answers are read."""
from pathlib import Path
exec(Path('work/linkage_keys_audit.py').read_text().replace('print(json.dumps(report,indent=2))',''))

out={'timestamp_only':{},'crosswalk':{},'crosswalk_plus_beep':{}}
gts={k:list(map(timestamp_ns,g[k])) for k in TIME_KEYS}
pts={k:list(map(timestamp_ns,p[k])) for k in TIME_KEYS}
combinations=[[k] for k in TIME_KEYS]+[
 ['timeStampStart','timeStampStop'],
 ['timeStampSent','timeStampStart','timeStampStop'],TIME_KEYS]
for cols in combinations:
 a=list(zip(*(gts[k] for k in cols)))
 b=list(zip(*(pts[k] for k in cols)))
 out['timestamp_only']['+'.join(cols)]=keyset_counts(a,b)

# Build candidate crosswalk only from globally unique exact 3-timestamp matches.
cols=['timeStampSent','timeStampStart','timeStampStop']
ak=list(zip(*(gts[k] for k in cols)))
bk=list(zip(*(pts[k] for k in cols)))
ac=Counter(ak);bc=Counter(bk)
ai={k:i for i,k in enumerate(ak) if ac[k]==1 and all(v is not None for v in k)}
bi={k:i for i,k in enumerate(bk) if bc[k]==1 and all(v is not None for v in k)}
common=ai.keys()&bi.keys()
forward={};reverse={}
for key in common:
 ga=norm(g['ppcode'][ai[key]]);pb=norm(p['uuid'][bi[key]])
 forward.setdefault(ga,set()).add(pb);reverse.setdefault(pb,set()).add(ga)
safe={a:next(iter(bs)) for a,bs in forward.items() if len(bs)==1 and len(reverse[next(iter(bs))])==1}
out['crosswalk']={
 'unique_3_timestamp_matched_beeps':len(common),
 'guilt_ids_with_any_candidate':len(forward),
 'pressure_ids_with_any_candidate':len(reverse),
 'guilt_ids_with_multiple_pressure_candidates':sum(len(v)>1 for v in forward.values()),
 'pressure_ids_with_multiple_guilt_candidates':sum(len(v)>1 for v in reverse.values()),
 'unambiguous_one_to_one_participant_pairs':len(safe),
 'guilt_rows_for_unambiguous_pairs':sum(norm(v) in safe for v in g['ppcode']),
 'pressure_rows_for_unambiguous_pairs':sum(norm(v) in set(safe.values()) for v in p['uuid'])}
for col in TIME_KEYS:
 a=list(zip((safe.get(norm(v)) for v in g['ppcode']),gts[col]))
 b=list(zip(map(norm,p['uuid']),pts[col]))
 out['crosswalk_plus_beep'][f'mapped_ppcode+{col}=uuid+{col}']=keyset_counts(a,b)
a=list(zip((safe.get(norm(v)) for v in g['ppcode']),*(gts[k] for k in TIME_KEYS)))
b=list(zip(map(norm,p['uuid']),*(pts[k] for k in TIME_KEYS)))
out['crosswalk_plus_beep']['mapped_ppcode+all_four_timestamps=uuid+all_four_timestamps']=keyset_counts(a,b)

# Beep sequence index semantics: id is not the participant identifier.
out['guilt_sequence_fields']={
 'id_equals_beep_rows':sum(norm(a)==norm(b) for a,b in zip(g['id'],g['beep'])),
 'ppcode_id_duplicate_keys':sum(n>1 for n in Counter(zip(map(norm,g['ppcode']),map(norm,g['id']))).values())}

(ROOT/'timestamp_linkage_counts.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(out,indent=2))
# Private scratch plan contains only row positions and original public IDs.
plan={'crosswalk':safe,'timestamp_fields':cols,
 'guilt_row_indices':[ai[k] for k in sorted(common)],
 'pressure_row_indices':[bi[k] for k in sorted(common)]}
(ROOT/'linkage_plan.json').write_text(json.dumps(plan),encoding='utf-8')

"""Save an exact matched subset after validating the user's >=80% gate.

Outcomes are copied mechanically and never displayed, summarized, filtered on,
or used for linkage. Only the unscaled pressure release is merged.
"""
from pathlib import Path
from collections import Counter
import csv,json,sys,hashlib
sys.path.insert(0,str(Path('work/packages').resolve()))
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

ROOT=Path('work/linkage');OUT=Path('outputs');OUT.mkdir(exist_ok=True)
counts=json.loads((ROOT/'linkage_counts.json').read_text())
match=json.loads((ROOT/'timestamp_linkage_counts.json').read_text())
plan=json.loads((ROOT/'linkage_plan.json').read_text())
n=match['timestamp_only']['timeStampSent+timeStampStart+timeStampStop']['one_to_one_matching_keys']
np=counts['files']['pressure_features.parquet']['rows']
ng=counts['files']['guilt_esm.csv']['rows']
people=match['crosswalk']['unambiguous_one_to_one_participant_pairs']
assert n/np>=.8 and people/774>=.8
assert n==len(plan['guilt_row_indices'])==len(plan['pressure_row_indices'])
assert match['crosswalk']['guilt_ids_with_multiple_pressure_candidates']==0
assert match['crosswalk']['pressure_ids_with_multiple_guilt_candidates']==0
assert match['timestamp_only']['timeStampSent+timeStampStart+timeStampStop+timeStampScheduled']['one_to_one_matching_keys']==n

# Read all fields only now, to perform an opaque copy after key-only validation.
with (ROOT/'guilt_esm.csv').open(encoding='utf-8-sig') as f:header=next(csv.reader(f))
g=pacsv.read_csv(ROOT/'guilt_esm.csv',convert_options=pacsv.ConvertOptions(
 column_types={c:pa.string() for c in header},strings_can_be_null=False))
p=pq.read_table('work/ztxmh_rev_features.parquet')
g=g.take(pa.array(plan['guilt_row_indices'],type=pa.int64()))
p=p.take(pa.array(plan['pressure_row_indices'],type=pa.int64()))

# Validate all four timestamps from the selected rows, with explicit epoch seconds.
for col in ['timeStampSent','timeStampStart','timeStampStop','timeStampScheduled']:
 gs=pc.multiply(pc.cast(g[col],pa.int64()),pa.scalar(1_000_000_000,pa.int64()))
 ps=pc.cast(pc.cast(p[col],pa.timestamp('ns')),pa.int64())
 assert pc.all(pc.equal(gs,ps)).as_py()
for a,b in zip(g['ppcode'].to_pylist(),p['uuid'].to_pylist()):assert plan['crosswalk'][a]==b

arrays=[pa.array([i+1 for i in plan['guilt_row_indices']],type=pa.int64()),
        pa.array([i+1 for i in plan['pressure_row_indices']],type=pa.int64())]
names=['link_guilt_record_1based','link_pressure_record_1based']
arrays += list(g.columns)+list(p.columns)
names += ['guilt_release__'+c for c in g.column_names]+['pressure_release__'+c for c in p.column_names]
merged=pa.Table.from_arrays(arrays,names=names)
pq.write_table(merged,OUT/'DISCONNECT_linked_42781_beeps.parquet',compression='zstd')

# Export the crosswalk only once per participant; include both pressure IDs.
keys=p.select(['uuid','connectionId','alias']).to_pydict()
meta={u:(c,a) for u,c,a in zip(keys['uuid'],keys['connectionId'],keys['alias'])}
with (OUT/'DISCONNECT_ID_crosswalk.csv').open('w',newline='',encoding='utf-8') as f:
 writer=csv.writer(f)
 writer.writerow(['guilt_ppcode','pressure_uuid','pressure_connectionId','pressure_alias','matched_beeps'])
 rowcounts=Counter(g['ppcode'].to_pylist())
 for gid,pid in sorted(plan['crosswalk'].items(),key=lambda x:int(x[0])):
  c,a=meta[pid]
  writer.writerow([gid,pid,c,a,rowcounts[gid]])

sources={
 'guilt_esm':{'url':'https://osf.io/download/qwjzn/','sha256':hashlib.sha256((ROOT/'guilt_esm.csv').read_bytes()).hexdigest()},
 'pressure_unscaled':{'url':'https://osf.io/download/pt4uv/','sha256':hashlib.sha256(Path('work/ztxmh_rev_features.parquet').read_bytes()).hexdigest()},
 'pressure_scaled':{'url':'https://osf.io/download/azdk5/','sha256':hashlib.sha256((ROOT/'pressure_scaled.parquet').read_bytes()).hexdigest()}}
summary={'status':'yes: pressure release is fully linkable as a subset of guilt release',
 'direct_id_matches':0,'crosswalk_participants':people,'matched_beeps':n,
 'pressure_participant_coverage_pct':100.0,'pressure_beep_coverage_pct':n/np*100,
 'guilt_participant_coverage_pct':people/1315*100,'guilt_beep_coverage_pct':n/ng*100,
 'threshold_denominator':'pressure release (the smaller file); also 100% of both releases within the 774 shared participants',
 'join_fields':['timeStampSent','timeStampStart','timeStampStop'],
 'normalization':'guilt Unix seconds -> UTC nanoseconds; pressure native timestamp -> UTC nanoseconds',
 'fourth_timestamp_validation':'timeStampScheduled agrees for every linked row',
 'crosswalk_join':'guilt ppcode -> pressure uuid, then uuid + timeStampStart',
 'outcome_handling':'Copied only to merged artifact, without display, summary, analysis, or use as linkage criteria.',
 'guilt_column_storage':'All source CSV fields retained as strings, including original missing-value tokens.',
 'sources':sources,'file_counts':counts['files'],'direct_id_tests':counts['id_comparisons'],
 'timestamp_tests':match,'merged_rows':merged.num_rows,'merged_columns':merged.num_columns}
(OUT/'DISCONNECT_linkage_audit.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps({k:summary[k] for k in ['status','crosswalk_participants','matched_beeps','pressure_beep_coverage_pct','guilt_participant_coverage_pct','guilt_beep_coverage_pct','merged_rows','merged_columns']},indent=2))
print('Saved merged file and ID crosswalk; no outcome values displayed.')

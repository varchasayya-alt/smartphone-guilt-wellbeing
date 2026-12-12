"""Deterministic participant split; outcome fields are copied without inspection."""
from pathlib import Path
import hashlib,json,sys
sys.path.insert(0,str(Path('work/packages').resolve()))
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

OUT=Path('outputs')
source=OUT/'DISCONNECT_linked_42781_beeps.parquet'
id_column='pressure_release__uuid'
ids=pq.read_table(source,columns=[id_column])[id_column].to_pylist()
assert ids and all(isinstance(u,str) and u for u in ids)
participants=set(ids)
assignment={u:int(hashlib.md5((u+'split-v1').encode('utf-8')).hexdigest(),16)%2 for u in participants}
holdout_mask=pa.array([assignment[u]==1 for u in ids],type=pa.bool_())
explore_mask=pc.invert(holdout_mask)

# All remaining columns are opaque payload, never displayed or summarized.
table=pq.read_table(source)
for name,mask in [('explore',explore_mask),('holdout',holdout_mask)]:
 pq.write_table(table.filter(mask),OUT/f'disconnect_{name}.parquet',compression='zstd')

# Validate saved artifacts by reading only UUIDs and schema metadata.
saved={}
for name,want in [('explore',0),('holdout',1)]:
 path=OUT/f'disconnect_{name}.parquet'
 part_ids=pq.read_table(path,columns=[id_column])[id_column].to_pylist()
 assert all(assignment[u]==want for u in part_ids)
 assert pq.read_schema(path).equals(pq.read_schema(source),check_metadata=True)
 saved[name]=part_ids
assert not (set(saved['explore'])&set(saved['holdout']))
assert set(saved['explore'])|set(saved['holdout'])==participants
assert len(saved['explore'])+len(saved['holdout'])==len(ids)
counts={name:{'participants':len(set(values)),'beeps':len(values)} for name,values in saved.items()}
Path('work/disconnect_split_counts.json').write_text(json.dumps(counts,indent=2),encoding='utf-8')
print(json.dumps(counts,indent=2))

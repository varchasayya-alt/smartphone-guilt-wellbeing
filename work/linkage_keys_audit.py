"""Linkage-only audit. Participant outcomes and activity answers are never loaded.

CSV parsing projects IDs and survey timing as strings; Parquet reads explicitly
selected key columns. All printed/saved results are linkage counts/metadata.
"""
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import csv, json, re, sys
sys.path.insert(0, str(Path('work/packages').resolve()))
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

ROOT=Path('work/linkage')
CSV_KEYS={
 'guilt_esm.csv':['ppcode','id','time_start','date','day','beep','time_start_UNIX','timeStampSent','timeStampStart','timeStampStop','timeStampScheduled'],
 'guilt_baseline.csv':['ppcode'],
 'pressure_intake.csv':['connectionId'],
 'pressure_socdem.csv':['uuid','connectionId'],
}
TIME_KEYS=['timeStampSent','timeStampStart','timeStampStop','timeStampScheduled']
PRESSURE_KEYS=['uuid','connectionId','alias','questionListName']+TIME_KEYS+[
 'timeZoneOffset','timeStampSent_offset','timeStampStart_offset','timeStampStop_offset',
 'timeStampScheduled_offset','day_rank','sent_daily_rank','sent_total_rank','startDate',
 'time_start_shift','time_sent_shift','time_scheduled_shift','time_stop_shift','question_shift',
 'time_wakeup']
EXAMPLE_KEYS=['uuid','connectionId','questionListName']+TIME_KEYS+[
 'timeZoneOffset','timeStampSent_offset','timeStampStart_offset','timeStampStop_offset',
 'timeStampScheduled_offset','day_rank','sent_daily_rank','sent_total_rank','startDate',
 'time_start_shift','time_sent_shift','time_scheduled_shift','time_stop_shift','question_shift',
 'time_wakeup','effective_start_time','start','stop','session_id']

def norm(v):
 if v is None:return None
 s=str(v).strip()
 if s in ('','NA','NaN','nan','null','None'):return None
 if re.fullmatch(r'-?\d+\.0+',s):s=s.split('.')[0]
 return s
def read_csv_keys(path,keys):
 return pacsv.read_csv(path,convert_options=pacsv.ConvertOptions(
  include_columns=keys,column_types={c:pa.string() for c in keys},
  strings_can_be_null=True)).to_pydict()
def read_parquet_keys(path,keys):
 table=pq.read_table(path,columns=keys)
 for i,field in enumerate(table.schema):
  if pa.types.is_timestamp(field.type) and field.type.tz:
   # Dropping timezone metadata retains the UTC instant, not wall-clock time.
   table=table.set_column(i,field.name,table.column(i).cast(pa.timestamp(field.type.unit)))
 return table.to_pydict()
def timestamp_ns(v):
 if v is None:return None
 if isinstance(v,datetime):
  if v.tzinfo is not None:v=v.astimezone(timezone.utc).replace(tzinfo=None)
  d=v-datetime(1970,1,1)
  return (d.days*86400+d.seconds)*1_000_000_000+d.microseconds*1000
 s=norm(v)
 if s is None:return None
 if re.fullmatch(r'-?\d+(\.\d+)?',s):
  n=Decimal(s)
  # Survey timestamps are epoch milliseconds or seconds, never ratings.
  factor=Decimal(1_000_000) if abs(n)>Decimal(1e11) else Decimal(1_000_000_000)
  return int(n*factor)
 try:return timestamp_ns(datetime.fromisoformat(s.replace('Z','+00:00')))
 except ValueError:return None
def unique_info(col):
 vals=[norm(x) for x in col]
 return {'distinct_nonmissing':len(set(vals)-{None}),'missing_rows':vals.count(None)}
def keyset_counts(left,right):
 a=Counter(k for k in left if all(v is not None for v in k))
 b=Counter(k for k in right if all(v is not None for v in k))
 common=a.keys()&b.keys()
 return {'matching_unique_keys':len(common),
 'left_rows_matched':sum(a[k] for k in common),
 'right_rows_matched':sum(b[k] for k in common),
 'one_to_one_matching_keys':sum(a[k]==1 and b[k]==1 for k in common),
 'left_duplicate_nonmissing_keys':sum(v>1 for v in a.values()),
 'right_duplicate_nonmissing_keys':sum(v>1 for v in b.values()),
 'left_missing_key_rows':len(left)-sum(a.values()),
 'right_missing_key_rows':len(right)-sum(b.values())}

data={name:read_csv_keys(ROOT/name,keys) for name,keys in CSV_KEYS.items()}
data['pressure_features.parquet']=read_parquet_keys('work/ztxmh_rev_features.parquet',PRESSURE_KEYS)
scaled_schema=pq.read_schema(ROOT/'pressure_scaled.parquet').names
data['pressure_scaled.parquet']=read_parquet_keys(ROOT/'pressure_scaled.parquet',[c for c in PRESSURE_KEYS if c in scaled_schema])
for n in ['example_app.csv','example_notif.csv','example_screen.csv']:
 with (ROOT/n).open(encoding='utf-8-sig') as f:header=next(csv.reader(f))
 data[n]=read_csv_keys(ROOT/n,[c for c in EXAMPLE_KEYS if c in header])

report={'scope':'Only ID, date, time, questionnaire and beep keys read. No outcome values loaded.','files':{},'id_comparisons':{},'beep_comparisons':{}}
g=data['guilt_esm.csv'];p=data['pressure_features.parquet']
for name,d in data.items():
 n=len(next(iter(d.values())))
 ids={c:unique_info(d[c]) for c in ['ppcode','id','uuid','connectionId','alias','session_id'] if c in d}
 item={'rows':n,'id_columns':ids,'timing_columns':[c for c in d if c not in ids and c!='questionListName']}
 if 'questionListName' in d:item['questionnaire_types']=dict(Counter(norm(x) for x in d['questionListName']))
 primary=next(c for c in ['ppcode','uuid','connectionId'] if c in d)
 if 'timeStampStart' in d:
  ks=list(zip(map(norm,d[primary]),map(timestamp_ns,d['timeStampStart'])))
  item['id_plus_start_uniqueness']=keyset_counts(ks,[]) 
 for idc in ids:
  vals=set(map(norm,d[idc]))-{None}
  for gc in ['ppcode','id']:
   common=vals&(set(map(norm,g[gc]))-{None})
   item.setdefault('overlap_with_guilt',{})[f'{gc}={idc}']={
    'matching_distinct_ids':len(common),
    'this_file_rows_with_matching_id':sum(norm(x) in common for x in d[idc]),
    'guilt_rows_with_matching_id':sum(norm(x) in common for x in g[gc])}
 report['files'][name]=item

for gc in ['ppcode','id']:
 for pc in ['uuid','connectionId','alias']:
  a=set(map(norm,g[gc]))-{None};b=set(map(norm,p[pc]))-{None}
  report['id_comparisons'][f'{gc}={pc}']={'guilt_ids':len(a),'pressure_ids':len(b),'matching_ids':len(a&b)}

for gt in TIME_KEYS+['time_start','time_start_UNIX']:
 for pt in TIME_KEYS+['timeStampStart_offset','timeStampSent_offset']:
  # Compare exact instants; no fuzzy matching and no outcome-based validation.
  a=list(zip(map(norm,g['ppcode']),map(timestamp_ns,g[gt])))
  b=list(zip(map(norm,p['uuid']),map(timestamp_ns,p[pt])))
  result=keyset_counts(a,b)
  if gt==pt or result['matching_unique_keys']:
   report['beep_comparisons'][f'ppcode+{gt}=uuid+{pt}']=result

ag=list(zip(map(norm,g['ppcode']),map(norm,g['day']),map(norm,g['beep'])))
bp=list(zip(map(norm,p['uuid']),map(norm,p['day_rank']),map(norm,p['sent_daily_rank'])))
report['beep_comparisons']['ppcode+day+beep=uuid+day_rank+sent_daily_rank']=keyset_counts(ag,bp)

# Check the two pressure versions using key fields only.
s=data['pressure_scaled.parquet']
pk=list(zip(map(norm,p['uuid']),map(timestamp_ns,p['timeStampStart'])))
sk=list(zip(map(norm,s['uuid']),map(timestamp_ns,s['timeStampStart'])))
report['pressure_versions_key_comparison']=keyset_counts(pk,sk)

# ID crosswalk consistency within pressure release, without printing identifiers.
report['pressure_id_mapping']={}
for a,b in [('uuid','connectionId'),('uuid','alias'),('connectionId','uuid')]:
 mapping={}
 for x,y in zip(p[a],p[b]):
  x,y=norm(x),norm(y)
  if x is not None and y is not None:mapping.setdefault(x,set()).add(y)
 report['pressure_id_mapping'][f'{a}->{b}']={'source_ids':len(mapping),'ids_with_multiple_targets':sum(len(v)>1 for v in mapping.values())}

(ROOT/'linkage_counts.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))

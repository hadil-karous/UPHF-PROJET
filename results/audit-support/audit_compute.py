"""Read-only audit of repository sources and recorded outputs; writes only this audit's annexes."""
import ast,collections,csv,hashlib,json,math,os,pathlib,re,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[2];OUT=ROOT/'results/audit-support'
def read(p):return p.read_text(encoding='utf-8-sig',errors='replace')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
files=[];summ=collections.defaultdict(lambda:{'files':0,'bytes':0});modules=[]
external=['results/runtime-audit/deps/','results/runtime-audit/plot-deps/','results/audit-support/']
text_ext={'.py','.ps1','.sh','.cc','.h','.ned','.ini','.yaml','.yml','.xml','.md','.js','.jsx','.ts','.tsx','.json','.toml','.cfg','.sumocfg','.txt','.html','.css'}
for base,dirs,names in os.walk(ROOT):
 dirs[:]=[d for d in dirs if d not in ['.git','__pycache__','node_modules']]
 for name in names:
  p=pathlib.Path(base)/name;rel=p.relative_to(ROOT).as_posix();stat=p.stat();cat='/'.join(rel.split('/')[:3]) if rel.startswith('results/') else rel.split('/')[0]
  summ[cat]['files']+=1;summ[cat]['bytes']+=stat.st_size
  item={'path':rel,'bytes':stat.st_size};files.append(item)
  if rel.startswith(tuple(external)):continue
  if rel.startswith('results/') and not rel.startswith('results/dashboard/'):continue
  if p.suffix not in text_ext and name not in ['Dockerfile','CMakeLists.txt','.gitmodules']:continue
  text=read(p);entry={'path':rel,'lines':len(text.splitlines()),'sha256':sha(p),'functions':[],'classes':[],'imports':[],'interfaces':[]}
  if p.suffix=='.py':
   try:
    tree=ast.parse(text)
    for n in ast.walk(tree):
     if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):entry['functions'].append([n.name,n.lineno])
     if isinstance(n,ast.ClassDef):entry['classes'].append([n.name,n.lineno])
     if isinstance(n,ast.Import):entry['imports'].extend(a.name for a in n.names)
     if isinstance(n,ast.ImportFrom):entry['imports'].append(n.module or '')
    entry['docstring']=(ast.get_docstring(tree) or '')[:1500]
   except SyntaxError as e:entry['parse_error']=str(e)
  else:
   entry['functions']=[[m.group(1),text[:m.start()].count('\n')+1] for m in re.finditer(r'(?:void|bool|double|int|std::\w+|function)\s+([\w:]+)\s*\(',text)]
  for i,line in enumerate(text.splitlines(),1):
   if re.search(r'create_(publisher|subscription)|/dev/shm|/its/|/simulator/|/perception/|/v2x_alert|/home/|socket\.|listen\(|set_transform|set_simulate_physics|sumo.*[Pp]ort|9001|9301|9601|9999',line):entry['interfaces'].append([i,line.strip()[:230]])
  modules.append(entry)
metrics={}
for family in ['scenario2-carla','scenario2-cosimulation','cosimulation','integrated']:
 parent=ROOT/'results'/family
 if not parent.exists():continue
 folders=[parent] if (parent/'report.json').exists() else sorted(p for p in parent.iterdir() if p.is_dir())
 for folder in folders:
  if not (folder/'report.json').exists():continue
  report=json.loads(read(folder/'report.json'));m={'report':report,'path':folder.relative_to(ROOT).as_posix()}
  if (folder/'positions.csv').exists():
   rows=list(csv.DictReader((folder/'positions.csv').open(encoding='utf-8-sig',newline='')));m['csv_rows']=len(rows)
   if rows:
    x='x' if 'x' in rows[0] else 'x_m';y='y' if 'y' in rows[0] else 'y_m';t='sumo_time' if 'sumo_time' in rows[0] else 'simulation_seconds' if 'simulation_seconds' in rows[0] else None
    ids=sorted({r.get('sumo_id','hero') for r in rows});m['vehicles']={}
    for sid in ids:
     pts=[r for r in rows if r.get('sumo_id','hero')==sid]
     m['vehicles'][sid]={'rows':len(pts),'displacement_m':math.hypot(float(pts[-1][x])-float(pts[0][x]),float(pts[-1][y])-float(pts[0][y])),'path_length_m':sum(math.hypot(float(b[x])-float(a[x]),float(b[y])-float(a[y])) for a,b in zip(pts,pts[1:]))}
     if t:m['vehicles'][sid].update({'first_time':float(pts[0][t]),'last_time':float(pts[-1][t])})
    speed='speed_m_s' if 'speed_m_s' in rows[0] else 'sumo_speed';m['max_speed_m_s']=max(float(r[speed]) for r in rows)
    if 'sync_position_error_m' in rows[0]:m['max_error_m']=max(float(r['sync_position_error_m']) for r in rows)
    if 'step' in rows[0]:m['unique_steps']=len({r['step'] for r in rows})
    if 'carla_frame' in rows[0]:m['unique_carla_frames']=len({r['carla_frame'] for r in rows})
  counter=collections.Counter();raw=collections.defaultdict(collections.Counter);last_fusion=[];fusion_n=collections.Counter();firstlast={};all_first=None;all_last=None
  if (folder/'ros-messages.jsonl').exists():
   for line in (folder/'ros-messages.jsonl').open(encoding='utf-8'):
    d=json.loads(line);topic=d['topic'];counter[topic]+=1;ts=d['wall_monotonic'];firstlast.setdefault(topic,[ts,ts])[1]=ts
    if topic.startswith('/simulator/'):
     try:
      h=bytes.fromhex(d['message']['hex']);raw[topic]['length_'+str(len(h))]+=1
      if len(h)>41:raw[topic]['btp40_'+str(int.from_bytes(h[40:42],'big'))]+=1
     except Exception:pass
    if topic=='/carla/hero/perceived_objects':
     obj=json.loads(d['message']['data']);last_fusion=obj.get('objects',[]);fusion_n[len(last_fusion)]+=1
   m['jsonl_counts']=dict(counter);m['raw_packet_summary']={k:dict(v) for k,v in raw.items()};m['last_fusion_objects']=last_fusion;m['fusion_object_count_histogram']=dict(fusion_n)
   m['wall_hz_from_jsonl']={k:(counter[k]-1)/(v[1]-v[0]) if v[1]>v[0] else None for k,v in firstlast.items()}
   m['counter_matches_report']={k:counter[k]==v.get('count') for k,v in report.get('topic_counts',{}).items() if k in counter}
  scalars=[]
  for f in (folder/'omnet-results').glob('*.sca'):
   for i,line in enumerate(read(f).splitlines(),1):
    if line.startswith('scalar ') and ('reception:count' in line or 'transmission:count' in line):scalars.append({'file':f.relative_to(ROOT).as_posix(),'line':i,'text':line})
  m['radio_scalars']=scalars;m['file_sha256']={p.name:sha(p) for p in folder.iterdir() if p.is_file() and p.suffix in ['.json','.csv','.jsonl','.sca','.png','.ply']}
  metrics[m['path']]=m
f2md={}
for folder in (ROOT/'results').glob('f2md*probe*'):
 rx=[];tx=[];alerts=list(folder.rglob('alert_*.json'))
 for p in folder.rglob('logjson_cpm_rx*.json'):
  try:rx.extend(dict(x,receiver_file=p.name) for x in json.loads(read(p)).get('CPM_RX',[]) if 'sourceId' in x)
  except Exception:pass
 for p in folder.rglob('logjson_cpm_tx*.json'):
  try:tx.extend(x for x in json.loads(read(p)).get('CPM_TX',[]) if x)
  except Exception:pass
 flags=[x for x in rx if x.get('checkfailed',0)>0]
 f2md[folder.name]={'rx_records':len(rx),'tx_records':len(tx),'flagged_rx_records':len(flags),'alert_files':len(alerts),'receiver_files':sorted({x['receiver_file'] for x in rx}),'rx_source_counts':dict(collections.Counter(str(x['sourceId']) for x in rx)),'rx_flag_values':dict(collections.Counter(str(x.get('checkfailed')) for x in rx)),'report':json.loads(read(folder/'report.json')) if (folder/'report.json').exists() else None}
 for p in alerts:json.loads(read(p))
versions={'git_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),'git_status_before':subprocess.check_output(['git','status','--short'],cwd=ROOT).decode(errors='replace')}
for name,obj in [('inventory.json',{'groups':dict(summ),'files':files,'modules':modules,'versions':versions}),('metrics-recomputed.json',metrics),('f2md-recomputed.json',f2md)]:
 (OUT/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')
lines=['# Index des modules lus pendant l’audit','', 'Les dépendances et fichiers générés sont regroupés dans inventory.json. Chaque entrée ci-dessous correspond à un fichier source/texte lu.','']
for m in modules:
 lines+=['## '+m['path'], '', 'Lignes : '+str(m['lines'])+' ; SHA-256 : `'+m['sha256']+'`.','', 'Classes : '+', '.join('%s (L%d)'%tuple(x) for x in m['classes'])+'.', 'Fonctions : '+', '.join('%s (L%d)'%tuple(x) for x in m['functions'])+'.','Imports : '+', '.join(sorted(set(m['imports'])))+'.','']
 for n,s in m['interfaces']:lines.append('- L%d : `%s`'%(n,s.replace('`','')))
 lines.append('')
(OUT/'INDEX_MODULES.md').write_text('\n'.join(lines),encoding='utf-8')
print('Source text files read:',len(modules),'all inventory entries:',len(files))
for key,m in metrics.items():print(key,{'rows':m.get('csv_rows'),'steps':m.get('unique_steps'),'error':m.get('max_error_m'),'CAM':sum(v for k,v in m.get('jsonl_counts',{}).items() if k.startswith('/its/cam/')),'CPM':sum(v for k,v in m.get('jsonl_counts',{}).items() if k.endswith('/cpm')),'report_error':m['report'].get('error')})
for k,v in f2md.items():print(k,{s:v[s] for s in ['rx_records','tx_records','flagged_rx_records','alert_files']})

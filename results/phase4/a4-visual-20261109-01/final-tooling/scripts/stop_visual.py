"""Stop only the viewer and exact scenario recorded by run-visual-demo.ps1."""
import json,pathlib,subprocess,time,os,signal
root=pathlib.Path(__file__).resolve().parents[1]
control=json.loads((root/'results/phase4/visual-control-current.json').read_text(encoding='utf-8-sig'))
source=pathlib.Path(control['source']);source.relative_to(root/'results/phase4')
attempt=source/'attempt-01'
for container,file,key,expected in [('exfmd-ros','running.json','pid','/repo/scripts/run_integrated_demo.py'),('exfmd-artery','artery-process.json','pid','/omnetpp/bin/opp_run')]:
    path=attempt/file
    if not path.exists():continue
    pid=json.loads(path.read_text())[key]
    code="import pathlib,os,signal,sys; p=int(sys.argv[1]); d=pathlib.Path('/proc')/str(p); f=d/'cmdline'; args=f.read_bytes().split(bytes([0])) if f.exists() else []; expected=sys.argv[2].encode(); environment=(d/'environ').read_bytes().split(bytes([0])) if args else []; assert not args or (expected in args and ('EXFMD_OUTPUT_DIR='+sys.argv[3]).encode() in environment), 'PID belongs to another scenario'; os.kill(p,signal.SIGTERM) if args else None"
    subprocess.run(['docker','exec',container,'python3','-c',code,str(pid),expected,'/repo/'+attempt.relative_to(root).as_posix()],capture_output=True,text=True)
print('Requested scenario shutdown. The orchestrator restores the containers it started.')

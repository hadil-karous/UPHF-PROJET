"""Run the CARLA/SUMO/ROS/Artery scenario with the existing runtime libraries."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import time
import shutil

ROOT=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser()
parser.add_argument('--case',required=True,help='Existing/new directory name under results/phase1')
parser.add_argument('--phase',choices=['phase1','phase4'],default='phase1')
parser.add_argument('--f2md',action='store_true',help='Explicit A4 live receive-only F2MD A3')
parser.add_argument('--visual',action='store_true',help='Archive real RGB sequences for the visual dashboard')
parser.add_argument('--container-prefix',default='exfmd')
parser.add_argument('--evidence-root',type=Path,help='Run archive directory within the repository')
parser.add_argument('--seed',type=int)
parser.add_argument('--steps',type=int,default=75)
parser.add_argument('--vehicles',type=int,choices=(1,2,3),default=3)
parser.add_argument('--spacing-m',type=float,default=7)
args=parser.parse_args()
if Path(args.case).name!=args.case or args.case in ('', '.', '..'): raise SystemExit('case must be a directory name')
if args.steps < 1 or not 6.5 <= args.spacing_m <= 30 or (args.seed is not None and args.seed < 0):
    parser.error('steps and seed must be in range and vehicle spacing must be 6.5 to 30 m')
evidence_root=(args.evidence_root or ROOT/'results'/args.phase).resolve()
evidence_root.relative_to(ROOT)
case=evidence_root/args.case
case.mkdir(exist_ok=True)
attempt=next(case/('attempt-%02d'%i) for i in range(1,100) if not (case/('attempt-%02d'%i)).exists())
attempt.mkdir(exist_ok=False)
sources=['scripts/run_integrated_demo.py','scripts/run_artery_diagnostic.py',
    'cosimulation/configs/gyrovia.yaml',
    'cosimulation/carla_multi_agent/fusion_detector.py','cosimulation/carla_multi_agent/vehicle_agent.py',
    'cosimulation/carla_multi_agent/perception_contract.py','artery-services/CarlaPerceptionService.cc',
    'artery-services/CarlaPerceptionService.h','artery-services/cpm/PerceptionCpm.h']
hashes={}
for relative in sources:
    target=attempt/'sources'/relative; target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ROOT/relative,target)
    hashes[relative]=hashlib.sha256(target.read_bytes()).hexdigest()
(attempt/'source-hashes.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
linux='/repo/'+attempt.relative_to(ROOT).as_posix()
core=('/repo/results/phase1/a1-e2e-20261106-161848/build/libartery_core.so' if args.f2md
      else '/repo/results/phase1/'+args.case+'/build/libartery_core.so')
f2md='/repo/results/phase3/calibration-20261108-190113/build/libartery_F2MD.so'
def docker(*cmd,**kwargs):
    return subprocess.run(['docker',*cmd],text=True,**kwargs)
def capture(*cmd):
    return docker(*cmd,capture_output=True,check=True).stdout
def start(name):
    state=json.loads(capture('inspect',name))[0]
    if not state['State']['Running']: capture('start',name)
initial=[json.loads(x) for x in capture('ps','-a','--format','{{json .}}').splitlines()]
(attempt/'docker-before.json').write_text(json.dumps(initial,indent=2),encoding='utf-8')
artery_container, ros_container, carla_container = (
    args.container_prefix+'-'+service for service in ('artery','ros','carla'))
for name in (artery_container, ros_container, carla_container): start(name)
common=['-e','EXFMD_OUTPUT_DIR='+linux,'-e','EXFMD_STEPS='+str(args.steps),
        '-e','EXFMD_SPACING_M='+str(args.spacing_m)]
if args.seed is not None: common+=['-e','EXFMD_SEED='+str(args.seed)]
if args.visual:common+=['-e','EXFMD_VISUAL=1']
if args.f2md: common+=['-e','EXFMD_A4_F2MD='+f2md,'-e',
    'EXFMD_CPM_SOURCE_ARCHIVE=/repo/results/phase1/a1-e2e-20261106-161848/attempt-02/sources']
for index in range(18):
    probe=docker('exec',*common,ros_container,'bash','/repo/scripts/cpm/live_ros.sh',
        '/repo/scripts/cpm/live_probe.py',capture_output=True,timeout=20)
    (attempt/('preflight-%02d.log'%index)).write_text(probe.stdout+probe.stderr,encoding='utf-8')
    if probe.returncode==0: break
    print('Waiting for CARLA readiness, attempt',index+1,flush=True)
    time.sleep(2)
else: raise SystemExit('CARLA not ready; see preflight logs')
capture('exec',*common,'-e','EXFMD_CPM_CORE='+core,artery_container,'python3','/repo/scripts/cpm/runtime.py')
# Refuse another tick owner or a live scenario in the project's own containers.
for container,pattern in [(ros_container,'^python3 /repo/scripts/run_integrated_demo.py$'),(artery_container,'^/omnetpp/bin/opp_run ' )]:
    running=docker('exec',container,'pgrep','-f',pattern,capture_output=True)
    if running.returncode==0: raise SystemExit('Scenario already running in '+container)
artery_log=(attempt/'artery.log').open('w',encoding='utf-8')
artery=subprocess.Popen(['docker','exec',*common,'-e','EXFMD_CPM_CORE='+core,
    '-e','EXFMD_VEHICLES='+str(args.vehicles),'-e','EXFMD_CPM_TRACE_DIR='+linux+'/cpm-tx',
    artery_container,'python3','/repo/scripts/run_artery_diagnostic.py'],stdout=artery_log,stderr=subprocess.STDOUT)
print('Evidence:',attempt,flush=True)
ros=None
try:
    # Check LISTEN in /proc; never open a spurious TraCI client connection.
    probe="from pathlib import Path; assert any(s[1].endswith(':226D') and s[3]=='0A' for s in (l.split() for l in Path('/proc/net/tcp').read_text().splitlines()[1:]))"
    for _ in range(60):
        if artery.poll() is not None: raise RuntimeError('Artery exited before SUMO readiness')
        ready=docker('exec',artery_container,'python3','-c',probe,capture_output=True)
        if ready.returncode==0: break
        time.sleep(.5)
    else: raise RuntimeError('SUMO did not listen on port 8813')
    process=json.loads((attempt/'artery-process.json').read_text())
    maps=capture('exec',artery_container,'cat','/proc/'+str(process['pid'])+'/maps')
    (attempt/'artery-memory-maps.txt').write_text(maps,encoding='utf-8')
    assert core in maps and '/artery/build/libartery_core.so' not in maps
    if args.f2md:
        assert f2md in maps and '/artery/build/src/artery/application/F2MD/libartery_F2MD.so' not in maps
    else: assert 'libartery_F2MD' not in maps
    with (attempt/'ros.log').open('w',encoding='utf-8') as log:
        ros=subprocess.Popen(['docker','exec',*common,'-e','EXFMD_FUSION_TRACE_DIR='+linux+'/fusion',
            ros_container,'bash','/repo/scripts/cpm/live_ros.sh','/repo/scripts/run_integrated_demo.py'],
            stdout=log,stderr=subprocess.STDOUT)
        code=ros.wait(timeout=max(300,4*args.steps))
    artery_code=artery.wait(timeout=20)
    result={'ros_exit_code':code,'artery_exit_code':artery_code,'core':core,
        'f2md_loaded':args.f2md,'nominal_steps':args.steps,'nominal_sumo_time_s':args.steps/20,
        'configured_seed':args.seed,'configured_vehicles':args.vehicles,'vehicle_spacing_m':args.spacing_m}
    (attempt/'execution.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)
    if code or artery_code: raise RuntimeError('Scenario failed; see logs')
finally:
    if ros is not None and ros.poll() is None and (attempt/'running.json').exists():
        pid=json.loads((attempt/'running.json').read_text())['pid']
        docker('exec',ros_container,'kill','-TERM',str(pid),capture_output=True)
        try: ros.wait(timeout=15)
        except subprocess.TimeoutExpired:
            docker('exec',ros_container,'kill','-KILL',str(pid),capture_output=True)
    # Stop only the exact recorded scenario process, never another container.
    if artery.poll() is None and (attempt/'artery-process.json').exists():
        pid=json.loads((attempt/'artery-process.json').read_text())['pid']
        docker('exec',artery_container,'kill','-TERM',str(pid),capture_output=True)
        try: artery.wait(timeout=10)
        except subprocess.TimeoutExpired:
            docker('exec',artery_container,'kill','-KILL',str(pid),capture_output=True)
    artery_log.close()

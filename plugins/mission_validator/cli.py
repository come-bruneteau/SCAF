"""Command line: inspect .miz, validate existing flights, generate demo flights, watch DCS missions."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import time
from zipfile import ZipFile

from .mission_reader import extract_plan, MissionReadError
from .validator import evaluate,RuleError

def write_json(path:Path,payload:dict):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('[SCAF mission_validator]',path)

def demo(directory:Path, count:int):
    directory.mkdir(parents=True,exist_ok=True)
    sample=directory/'telemetry.jsonl'
    with sample.open('w',encoding='utf-8') as f:
        for i in range(count):
            t=i*.2
            packet={'protocol':'scaf.telemetry','version':1,'type':'aircraft.state','sequence':i+1,
                    'timestamp':t,'aircraft':{'type':'M-2000C'},
                    'data':{'speed_mps':175+20*math.sin(t/12),'altitude_m':2500+400*math.sin(t/25),
                            'fuel_internal_kg':2000-t*.5,'fuel_external_kg':0,
                            'acceleration_g':{'x':0,'y':1+1.2*math.sin(t/9),'z':0},
                            'position':{'lat_deg':44.8,'lon_deg':-0.6,'alt_m':2500}}}
            f.write(json.dumps(packet)+'\n')
    print(f'[SCAF mission_validator] Synthetic flight: {count} samples -> {sample}')

def watch(pointer:Path,output:Path,interval:float, sessions_dir:Path|None=None, rules_path:Path|None=None):
    print('[SCAF mission_validator] Waiting for DCS hook:',pointer,flush=True)
    previous=None
    validated=set()
    spec=None
    if rules_path:
        spec=json.loads(rules_path.read_text(encoding='utf-8'))
    try:
        while True:
            if pointer.is_file():
                try:
                    candidate=pointer.read_text(encoding='utf-8-sig').strip().strip('"')
                    p=Path(candidate)
                    # No data may come from untrusted network; pointer is local file.
                    identity=(candidate,p.stat().st_mtime_ns) if p.is_file() else (candidate,None)
                    if identity!=previous:
                        previous=identity
                        if p.is_file():
                            try:
                                plan=extract_plan(p);write_json(output,plan)
                                print('[SCAF mission_validator] Loaded mission:',p,flush=True)
                            except (OSError,MissionReadError,ValueError) as e:
                                print('[SCAF mission_validator] Mission not imported:',e,flush=True)
                        else: print('[SCAF mission_validator] Mission file inaccessible:',candidate,flush=True)
                except (OSError,ValueError) as e:print('[SCAF mission_validator] Hook read error:',e,flush=True)
            if spec is not None and sessions_dir is not None and sessions_dir.is_dir():
                for meta_path in sorted(sessions_dir.glob('*/metadata.json')):
                    folder=meta_path.parent
                    if folder in validated:
                        continue
                    try:
                        meta=json.loads(meta_path.read_text(encoding='utf-8'))
                        if meta.get('completed') is True:
                            result=evaluate(folder,spec)
                            write_json(folder/'mission_validation.json',result)
                            print('[SCAF mission_validator] Closed session:',folder.name,'->',result['overall'],flush=True)
                            validated.add(folder)
                    except (OSError,ValueError,TypeError) as e:
                        print('[SCAF mission_validator] Session validation error:',e,flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:print('\n[SCAF mission_validator] Watch stopped')

def main():
    ap=argparse.ArgumentParser(description='SCAF Mission Validator')
    sub=ap.add_subparsers(dest='command',required=True)
    a=sub.add_parser('inspect',help='Safely import DCS .miz without DCS');a.add_argument('miz',type=Path);a.add_argument('--out',type=Path,default=Path('data/mission_validator/mission_plan.json'))
    a=sub.add_parser('validate',help='Evaluate recorded telemetry JSONL');a.add_argument('session',type=Path);a.add_argument('--rules',type=Path,default=Path('plugins/mission_validator/rules.example.json'));a.add_argument('--out',type=Path)
    a=sub.add_parser('demo',help='Generate synthetic telemetry without DCS');a.add_argument('--out',type=Path,default=Path('data/mission_validator/demo-flight'));a.add_argument('--samples',type=int,default=300)
    a=sub.add_parser('watch',help='Automatically detect mission path from DCS hook');a.add_argument('--pointer',type=Path,required=True);a.add_argument('--out',type=Path,default=Path('data/mission_validator/mission_plan.json'));a.add_argument('--interval',type=float,default=1.0);a.add_argument('--sessions-dir',type=Path);a.add_argument('--rules',type=Path)
    args=ap.parse_args()
    try:
        if args.command=='inspect':write_json(args.out,extract_plan(args.miz))
        elif args.command=='validate':
            spec=json.loads(args.rules.read_text(encoding='utf-8'))
            result=evaluate(args.session,spec)
            write_json(args.out or (args.session/'mission_validation.json'),result)
            print('RESULT:',result['overall'])
        elif args.command=='demo':
            if not 1<=args.samples<=100000:ap.error('samples must be 1..100000')
            demo(args.out,args.samples)
        elif args.command=='watch':
            if args.interval<=0:ap.error('interval must be positive')
            watch(args.pointer,args.out,args.interval,args.sessions_dir,args.rules)
    except (OSError,ValueError,RuleError,MissionReadError,json.JSONDecodeError) as e:
        ap.exit(1,f'[SCAF mission_validator] ERROR: {e}\n')
if __name__=='__main__':main()

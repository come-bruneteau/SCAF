"""Deterministic offline SCAF mission validation (option A, Mission Validator).

Units: altitude ASL meters, IAS m/s, G dimensionless. This does not
infer mission success, landing, waypoints, or aircraft-specific safe limits.
"""
from __future__ import annotations

from datetime import datetime,timezone
import json
from pathlib import Path

from core.models.aircraft_state import AircraftState,TelemetryValidationError

class RuleError(ValueError):pass

TYPES={'altitude_range': 'altitude_asl_m', 'ias_range':'indicated_airspeed_mps', 'g_range':'normal_g'}

def validate_rules(spec:dict)->list[dict]:
    rules=spec.get('rules')
    if not isinstance(rules,list) or not rules:raise RuleError('rules must be a non-empty array')
    ids=set();out=[]
    for r in rules:
        if not isinstance(r,dict) or r.get('type') not in TYPES or not isinstance(r.get('id'),str) or not r['id']:
            raise RuleError('Invalid rule id or type')
        if r['id'] in ids:raise RuleError('Duplicate rule id');ids.add(r['id'])
        if 'id' not in ids:pass
        if set(r)-{'id','type','min','max','severity'}:raise RuleError('Unknown rule property')
        low,high=r.get('min'),r.get('max')
        if not all(type(v) in (float,int) for v in (low,high)) or low>high:
            raise RuleError('Invalid numerical range')
        if r['type'] in ('altitude_range','ias_range') and low<0 and r['type']=='ias_range':raise RuleError('IAS cannot be negative')
        ids.add(r['id']);out.append(r)
    return out

def evaluate(session_dir:Path,spec:dict)->dict:
    session_dir=Path(session_dir)
    rules=validate_rules(spec)
    states=[{'rule_id':r['id'],'type':r['type'],'status':'UNKNOWN','checked_samples':0,
             'missing_samples':0,'violations':0,'first_violation':None,'observed_min':None,'observed_max':None} for r in rules]
    path=session_dir/'telemetry.jsonl'
    if not path.is_file():raise FileNotFoundError(path)
    processed=0; invalid=0
    with path.open(encoding='utf-8') as flight:
      for line in flight:
          if not line.strip():continue
          try:
              entry=json.loads(line)
              if not isinstance(entry,dict):raise ValueError('Not object')
              # SCAF FlightSession appends either the wire packet directly or a
              # wrapper that includes original `packet`.
              packet=entry.get('packet',entry)
              if 'protocol' not in packet:
                  packet=entry.get('telemetry',packet)
              state=AircraftState.from_packet(packet)
          except (ValueError,TypeError,KeyError,TelemetryValidationError):
              invalid+=1;continue
          processed+=1
          for rule,out in zip(rules,states):
              name=TYPES[rule['type']];v=getattr(state,name)
              if v is None:
                  out['missing_samples']+=1;continue
              out['checked_samples']+=1
              out['observed_min']=v if out['observed_min'] is None else min(out['observed_min'],v)
              out['observed_max']=v if out['observed_max'] is None else max(out['observed_max'],v)
              if not rule['min']<=v<=rule['max']:
                  out['violations']+=1
                  if out['first_violation'] is None:out['first_violation']={'sequence':state.sequence,'model_time_s':state.model_time_s,'value':v}
    for out in states:
        out['status']='FAIL' if out['violations'] else ('PASS' if out['checked_samples'] else 'UNKNOWN')
    return {'format':'scaf.validation.v1','mission':spec.get('mission','unspecified'),
            'session_dir':str(session_dir.resolve()),'rules':states,
            'samples_valid':processed,'samples_invalid':invalid,
            'overall':'FAIL' if any(r['status']=='FAIL' for r in states) else ('PASS' if all(r['status']=='PASS' for r in states) else 'UNKNOWN')}

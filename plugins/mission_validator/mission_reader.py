"""Conservative, non-executing DCS .miz mission-table reader.

Only data-only Lua table syntax is supported. Never execute embedded Lua or
read extra archive members. Unsupported expressions fail closed.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import zipfile

MAX_MIZ_BYTES = 48 * 1024 * 1024
MAX_MISSION_BYTES = 12 * 1024 * 1024
MAX_NODES = 200000

class MissionReadError(ValueError):
    pass

_TOKEN = re.compile(r'''\s+|--\[(=*)\[.*?\]\1\]|--[^\r\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:0[xX][\da-fA-F]+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)|[A-Za-z_][A-Za-z_0-9]*|[{}\[\]=,;+-]''',re.S)
class Parser:
    def __init__(self, src: str):
        self.tokens=[]
        pos=0
        for m in _TOKEN.finditer(src):
            if m.start()!=pos: raise MissionReadError(f'Unsupported Lua expression near offset {pos}')
            s=m.group(); pos=m.end()
            if not s.isspace() and not s.startswith('--'): self.tokens.append(s)
            if len(self.tokens)>MAX_NODES: raise MissionReadError('Mission is too complex')
        if pos != len(src): raise MissionReadError(f'Unsupported Lua expression near offset {pos}')
        self.i=0
    def peek(self): return self.tokens[self.i] if self.i<len(self.tokens) else None
    def take(self, token=None):
        s=self.peek()
        if s is None or (token is not None and s!=token):raise MissionReadError(f'Expected {token!r}, got {s!r}')
        self.i+=1;return s
    def value(self,depth=0):
        if depth>80:raise MissionReadError('Nested too deep')
        x=self.peek()
        if x=='{':return self.table(depth+1)
        if x in ('+', '-'): sign=-1 if self.take()=='-' else 1; v=self.value(depth+1);return sign*v if type(v) in (int,float) else self.invalid()
        if x in ('true','false','nil'): self.take(); return {'true':True,'false':False,'nil':None}[x]
        if x and x[0] in ('"',"'"):
            self.take()
            try:return bytes(x[1:-1], 'utf-8').decode('unicode_escape') if '\\' in x else x[1:-1]
            except UnicodeError:raise MissionReadError('Invalid Lua string')
        if x and re.fullmatch(r'0[xX][\da-fA-F]+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',x):
            self.take();return int(x,16) if x.lower().startswith('0x') else float(x)
        # Lua expressions, calls, variables must NOT be evaluated.
        raise MissionReadError(f'Unsupported Lua value {x!r}')
    @staticmethod
    def invalid():raise MissionReadError('Expected numeric expression')
    def table(self,depth):
        self.take('{'); result={}; implicit=1
        while self.peek()!='}':
            if self.peek() is None:raise MissionReadError('Unclosed table')
            if self.peek() in (',',';'):self.take();continue
            if self.peek()=='[':
                self.take('[');key=self.value(depth+1);self.take(']');self.take('=');val=self.value(depth+1)
            elif self.i+1<len(self.tokens) and self.tokens[self.i+1]=='=' and re.fullmatch('[a-zA-Z_][a-zA-Z_0-9]*',self.peek() or ''):
                key=self.take();self.take('=');val=self.value(depth+1)
            else:
                key=implicit;implicit+=1;val=self.value(depth+1)
            if not isinstance(key,(str,int,float)):raise MissionReadError('Invalid table key')
            result[key]=val
            if self.peek() not in (',',';','}'):
                raise MissionReadError('Expected table separator')
        self.take('}');return result

def load_miz(path:Path)->dict:
    path=Path(path)
    if path.suffix.lower()!='.miz' or not path.is_file():raise MissionReadError('Expected existing .miz file')
    if path.stat().st_size>MAX_MIZ_BYTES:raise MissionReadError('MIZ too large')
    try:
        with zipfile.ZipFile(path) as z:
            candidates=[n for n in z.namelist() if n=='mission']
            if len(candidates)!=1:raise MissionReadError('Missing unique mission table')
            info=z.getinfo('mission')
            if info.file_size>MAX_MISSION_BYTES:raise MissionReadError('Mission table too large')
            raw=z.read(info).decode('utf-8-sig')
    except (zipfile.BadZipFile,UnicodeError,RuntimeError) as e:raise MissionReadError(str(e)) from e
    # Only parse `mission = {...}`; allow common trailing whitespace/comments, no execution.
    p=Parser(raw)
    if p.take()!='mission':raise MissionReadError('Expected mission assignment')
    p.take('=');mission=p.value()
    if not isinstance(mission,dict):raise MissionReadError('Invalid mission table')
    # Other expressions at file tail are deliberately ignored, not executed.
    return mission

def _get(obj,key,default=None):return obj.get(key,default) if isinstance(obj,dict) else default

def extract_plan(path:Path)->dict:
    mission=load_miz(path)
    groups=[]
    coalitions=_get(mission,'coalition',{})
    for side in ('blue','red','neutrals'):
        countries=_get(_get(coalitions,side,{}),'country',{})
        if not isinstance(countries,dict):continue
        for c in countries.values():
            planes=_get(_get(c,'plane',{}),'group',{})
            helicopters=_get(_get(c,'helicopter',{}),'group',{})
            for kind,collection in [('plane',planes),('helicopter',helicopters)]:
                if not isinstance(collection,dict):continue
                for g in collection.values():
                    if not isinstance(g,dict):continue
                    units=_get(g,'units',{})
                    unitlist=[u for u in units.values() if isinstance(u,dict)] if isinstance(units,dict) else []
                    flyable=any(str(_get(u,'skill','')).lower() in ('player','client') for u in unitlist)
                    if not flyable:continue
                    route=_get(_get(g,'route',{}),'points',{})
                    points=[]
                    if isinstance(route,dict):
                        for k,wp in sorted(route.items(),key=lambda x:float(x[0]) if isinstance(x[0],(int,float)) else 0):
                            if isinstance(wp,dict):
                                points.append({'name':_get(wp,'name'), 'x_m':_get(wp,'x'), 'y_m':_get(wp,'y'),
                                               'altitude_m':_get(wp,'alt'),'speed_mps':_get(wp,'speed')})
                    groups.append({'name':_get(g,'name'), 'coalition':side,'kind':kind,
                                   'units':[{'name':_get(u,'name'),'type':_get(u,'type'),'skill':_get(u,'skill')} for u in unitlist],
                                   'waypoints':points})
    return {'format':'scaf.mission-plan.v1','source_miz':str(Path(path).resolve()),
            'theatre':_get(mission,'theatre'),'flyable_groups':groups,
            'note':'DCS route x/y are terrain coordinates, NOT latitude/longitude. Navigation can be evaluated when matching local-position telemetry is recorded.'}

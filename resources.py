"""Read selected Neverwinter Nights resources without extracting an archive."""
import io
from bisect import bisect_left
import re
import struct
from collections import OrderedDict, defaultdict
from sys import getsizeof
import limits as L
from dataclasses import dataclass,field,replace
from pathlib import Path

import numpy as np
from PIL import Image

from models import weapon_effect_geometry

TYPES = {3:'tga', 6:'plt', 2002:'mdl', 2017:'2da', 2033:'dds', 2072:'mtr'}
ARCHIVES = {'.hak','.mod','.erf'}
TEXTURE_SUFFIXES = ('.plt','.dds','.tga','.png')
EXTS = {'.'+t for t in TYPES.values()} | set(TEXTURE_SUFFIXES)
READ_LIMITS = {'.2da': L.TABLE_BYTES, '.mdl': L.MODEL_BYTES, '.mtr': L.MATERIAL_BYTES}

@dataclass(frozen=True)
class Resource:
    name: str
    path: Path
    offset: int
    length: int
    stamp: int
    label: str = field(default="",compare=False)

    def read(self):
        limit=READ_LIMITS.get(self.name[-4:],L.RESOURCE_BYTES)
        if not 0<=self.length<=limit:
            raise ValueError(f'{self.name} exceeds the {limit//L.MiB} MiB resource limit')
        if self.path.stat().st_mtime_ns != self.stamp:
            raise ValueError(f'{self.path.name} has changed. Scan sources again.')
        with self.path.open('rb') as stream:
            stream.seek(self.offset)
            data = stream.read(self.length)
        if len(data) != self.length:
            raise ValueError(f'Truncated {self.name}')
        return data

    @property
    def origin(self):
        return self.label or self.name

    @property
    def legacy_origin(self):
        # Used only to match old recipes to explicitly selected local files.
        return str(self.path) + (' / '+self.name if self.offset else '')


def key_entries(path):
    size=path.stat().st_size
    if size>L.RESOURCE_BYTES:
        raise ValueError('KEY index is too large')
    with path.open('rb') as stream:
        data=stream.read(size+1)
    if len(data)>L.RESOURCE_BYTES:
        raise ValueError('KEY index is too large')
    if data[:8]!=b'KEY V1  ':
        raise ValueError('Expected a NWN KEY V1 index')
    count,n,off,resources=struct.unpack_from('<4I',data,8)
    if count>L.BIF_BANKS or n>L.KEY_ENTRIES or off+count*12>len(data) or resources+22*n>len(data):
        raise ValueError('Bad KEY offsets')
    banks=[]
    bank_entries=0
    for i in range(count):
        _,p,size,_=struct.unpack_from('<IIHH',data,off+12*i)
        name=data[p:p+size].rstrip(b'\0').decode('latin1').replace('\\','/').split('/')[-1]
        if not re.fullmatch(r'[\w. -]+\.bif',name,re.I):
            raise ValueError('Invalid BIF name')
        bank=path.parent/name
        if not bank.is_file():
            bank=path.parent/name.lower()
        if bank.is_symlink() or not bank.is_file():
            raise ValueError('Use a KEY next to its original BIFs')
        with bank.open('rb') as stream:
            header=stream.read(20)
            if header[:8]!=b'BIFFV1  ':
                raise ValueError('Expected BIFF V1 in '+name)
            length,_,offset=struct.unpack_from('<3I',header,8)
            bank_entries+=length
            if length>L.BANK_ENTRIES or bank_entries>L.KEY_ENTRIES:
                raise ValueError('Invalid BIF resource count')
            stream.seek(offset)
            banks.append((bank,bank.stat(),stream.read(16*length)))
    for name,t,rid in struct.iter_unpack('<16sHI',data[resources:resources+n*22]):
        if t not in TYPES:
            continue
        bank,stat,info=banks[rid>>20]
        index=rid&0xfffff
        _,offset,size,kind=struct.unpack_from('<4I',info,index*16)
        if kind!=t or offset+size>stat.st_size:
            raise ValueError('KEY and BIF disagree for '+str(bank))
        key=name.partition(b'\0')[0].decode('latin1').lower()+'.'+TYPES[t]
        yield Resource(key,bank,offset,size,stat.st_mtime_ns)


def entries(path):
    if path.suffix.lower()=='.key':
        yield from key_entries(path)
        return
    stat = path.stat()
    if path.suffix.lower() not in ARCHIVES:
        if path.suffix.lower() in EXTS:
            yield Resource(path.name.lower(), path, 0, stat.st_size, stat.st_mtime_ns)
        return
    with path.open('rb') as stream:
        header = stream.read(32)
        if header[:8] not in (b'HAK V1.0',b'MOD V1.0',b'ERF V1.0'):
            raise ValueError(f'{path.name} is not a V1.0 HAK, MOD or ERF')
        n,_,keys,res = struct.unpack_from('<4I',header,16)
        if n > L.ARCHIVE_ENTRIES or keys+n*24>stat.st_size or res+n*8>stat.st_size:
            raise ValueError(f'Invalid index in {path.name}')
        stream.seek(keys)
        key_data = stream.read(n*24)
        stream.seek(res)
        info = stream.read(n*8)
        for name,i,t,_ in struct.iter_unpack('<16sIHH',key_data):
            if t not in TYPES:
                continue
            start,size = struct.unpack_from('<II',info,i*8)
            if start+size>stat.st_size:
                raise ValueError(f'Invalid entry in {path.name}')
            key = name.partition(b'\0')[0].decode('latin1').lower()+'.'+TYPES[t]
            yield Resource(key,path,start,size,stat.st_mtime_ns)


def table(data):
    if len(data)>L.TABLE_BYTES:
        raise ValueError('2DA exceeds the source size limit')
    def records():
        with io.TextIOWrapper(io.BytesIO(data),encoding='utf-8-sig',errors='replace') as stream:
            for line in stream:
                if len(line)>L.TABLE_LINE:
                    raise ValueError('2DA line too long')
                line=line.strip()
                if line and not line.startswith('//'):
                    yield line
    lines=records()
    if next(lines,'').upper()!='2DA V2.0':
        raise ValueError('Expected a text 2DA V2.0 table')
    header=next(lines,'')
    if header.lower().startswith('default:'):
        header=next(lines,'')
    cols=header.lower().split()
    if not cols or len(cols)>L.TABLE_COLUMNS:
        raise ValueError('Invalid column count in 2DA')
    rows = {}
    cells=0
    for line in lines:
        fields = [x.strip('"') for x in re.findall(r'"[^"]*"|\S+',line)]
        cells+=len(fields)-1
        if len(rows)>=L.TABLE_ROWS or cells>L.TABLE_CELLS:
            raise ValueError('2DA exceeds the row or cell limit')
        key = fields.pop(0)
        if key in rows:
            raise ValueError('Duplicate 2DA row '+key)
        rows[key] = dict(zip(cols,fields))
    return rows


def table_bytes(rows):
    # Count stored row dictionaries and strings, counting shared column names once.
    columns=set()
    size=getsizeof(rows)
    for key,row in rows.items():
        columns.update(row)
        size+=getsizeof(key)+getsizeof(row)+sum(map(getsizeof,row.values()))
    return size+sum(map(getsizeof,columns))


class Library:
    def __init__(self, paths):
        self.files = defaultdict(list)
        self.tables = []
        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.model_counts=OrderedDict()
        self.source_order=[]
        if not isinstance(paths,list) or len(paths)>L.SOURCES:
            raise ValueError(f'Choose up to {L.SOURCES} sources')
        self.paths = list(dict.fromkeys(str(Path(p).expanduser().resolve()) for p in paths if p.strip()))
        scanned=resources=0
        for number,root in enumerate(map(Path,self.paths),1):
            self.source_order.append(root.name if root.is_file() else 'Folder')
            if not root.exists():
                raise ValueError(f'Source not found: {root}')
            if root.is_dir():
                items=[]
                for p in root.rglob('*'):
                    scanned+=1
                    if scanned>L.SCAN_ENTRIES:
                        raise ValueError('Too many directory entries. Select narrower source folders.')
                    if (p.suffix.lower() in EXTS|ARCHIVES and p.is_file() and not p.is_symlink()
                            and not any(d.startswith('icon-run-') for d in p.relative_to(root).parts)):
                        items.append(p)
                        if len(items)>L.RESOURCES:
                            raise ValueError('Too many source files. Choose fewer folders.')
                items.sort(key=lambda p:(p.suffix.lower() in ARCHIVES,str(p)))
            elif root.is_file():
                items = [root]
            else:
                raise ValueError('Select regular files or folders as sources.')
            for path in items:
                for item in entries(path):
                    resources+=1
                    if resources>L.RESOURCES:
                        raise ValueError(f'Select fewer sources. Limit of {L.RESOURCES:,} resources per scan.')
                    if item not in self.files[item.name]:
                        # The source position identifies each root without publishing it.
                        # Count copies to distinguish repeated names inside one folder.
                        copies=self.files[item.name]
                        position=f'Source {number}'
                        if copies:
                            position+=f' (copy {len(copies)+1})'
                        if item.offset:
                            position+=' · '+item.path.name
                        item=replace(item,label=position+' · '+item.name)
                        copies.append(item)
                        if item.name.endswith('.2da'):
                            if len(self.tables)>=L.TABLES:
                                raise ValueError('Too many 2DA files. Choose fewer sources.')
                            self.tables.append(item)
        self.table_names = {t.origin:t.name for t in self.tables}
        self.legacy_tables={t.legacy_origin:t.origin for t in self.tables}
        self.models = sorted(n[:-4] for n in self.files if n.endswith('.mdl'))
        self.textures = sorted(n for n in self.files if n.endswith(TEXTURE_SUFFIXES))
        self.names = set(self.models)
        self.body_variants = defaultdict(set)
        self.body_codes = set()
        for model in self.models:
            match = re.fullmatch(r'(p[fm][a-z]\d+)(_.+)',model)
            if match:
                self.body_variants[match[2]].add(match[1])
                self.body_codes.add(match[1])
        if not self.files:
            raise ValueError('No supported resources in those locations.')
        self.weapon_fx=self.identify_weapon_fx()

    def identify_weapon_fx(self):
        # A registered FX model can have triangles. A physical part can also
        # have emitters. Prefer the item-property table over either heuristic.
        source=self.default('iprp_visualfx.2da')
        try:
            suffixes={r.get('modelsuffix','').lower() for r in self.rows(source).values()}
        except (OSError,ValueError):
            # A missing or unreadable optional table must not stop other work.
            suffixes=set()
        effects={}
        for name in self.models:
            if not name.startswith('w') or '_' not in name:
                continue
            stem,marker,code=name.rpartition('_fx')
            if marker and stem and code and code in suffixes:
                effects[name]='iprp_visualfx.2da · ModelSuffix '+code
                continue
            # Never reject numbered physical parts or empty placeholders here.
            if not marker and not re.fullmatch(r'w[a-z0-9_]+_[a-z]+',name):
                continue
            try:
                ref=self.files[name+'.mdl'][0]
                if ref.length>L.WARN_MODEL_BYTES:
                    continue  # Don't open an oversized model during a background scan.
                reason=weapon_effect_geometry(name,ref.read())
            except (ValueError,IndexError,KeyError,struct.error,OSError,OverflowError,RecursionError):
                # Unclassified models stay visible. Loading one gives the normal diagnostic.
                continue
            if reason:
                effects[name]=reason
        return effects

    def rows(self,source):
        source=self.legacy_tables.get(source,source)
        if not source:
            return {}
        if source in self.cache:
            self.cache.move_to_end(source)
            return self.cache[source][0]
        ref = next((t for t in self.tables if t.origin==source),None)
        if ref is None:
            raise ValueError('Table no longer in selected sources. Select it again.')
        rows=table(ref.read())
        size=table_bytes(rows)
        if size<=L.CACHE_BYTES:
            while self.cache and (len(self.cache)>=L.CACHE_TABLES or self.cache_bytes+size>L.CACHE_BYTES):
                _,(_,old_size)=self.cache.popitem(last=False)
                self.cache_bytes-=old_size
            self.cache[source]=(rows,size)
            self.cache_bytes+=size
        return rows

    def default(self,name):
        return next((t.origin for t in self.tables if t.name==name),'')

    def matching_prefixes(self,templates):
        """Resolve either side of a paired part, and custom {prefix} patterns."""
        codes=set()
        for name in templates:
            if name.startswith('{prefix}_') and name.count('{prefix}')==1:
                codes.update(self.body_variants.get(name[len('{prefix}'):],()))
            else:
                codes.update(p for p in self.body_codes if name.replace('{prefix}',p) in self.names)
        return sorted(codes,key=lambda p:(p[:3],int(p[3:]),p))

    def row_options(self,source,column='',prefix='pfh0',pattern=''):
        """Classify rows against this exact table and mapping, retaining their IDs."""
        source=self.legacy_tables.get(source,source)
        self.check_mapping(column,prefix,pattern)
        data=self.rows(source)
        cols=list(dict.fromkeys(col for row in data.values() for col in row))
        name=self.table_names.get(source,'')
        note=''
        if pattern:
            if not re.fullmatch(r'(?:[a-zA-Z0-9_.-]|\{[a-zA-Z0-9_]+\})+',pattern):
                note='Use literal letters, digits, underscores or {field} placeholders.'
            else:
                unknown=set(re.findall(r'\{(\w+)\}',pattern))-set(cols)-{'prefix','number','row'}
                if unknown:
                    note='Unknown pattern fields for this table: '+', '.join(sorted(unknown))
        elif column:
            if column not in cols:
                note='Choose a column in the current 2DA.'
        elif not (name.startswith('parts_') or 'itemclass' in cols or 'modelname' in cols):
            note='Choose a model column or set a model pattern for this table.'
        uses_prefix=('{prefix}' in pattern if pattern else
                     not column and name.startswith('parts_') and
                     'itemclass' not in cols and 'modelname' not in cols)
        prefixes={} if uses_prefix else None
        out=[]
        checks=0
        for key,record in data.items():
            info=' · '.join(v for col in ('label','itemclass','modelname')
                            if (v:=record.get(col)) and v!='****')
            if not info and record.get('acbonus') not in (None,'','****'):
                info='AC '+record['acbonus']
            if not any(v and v!='****' for v in record.values()):
                status='empty row'
            elif note:
                status='no mapping'
            elif uses_prefix:
                templates=self._mapped_models(data,source,key,column,'{prefix}',pattern)
                checks+=sum(1 if t.startswith('{prefix}_') and t.count('{prefix}')==1 else len(self.body_codes) for t in templates)
                if checks>L.PREFIX_CHECKS:
                    raise ValueError('Too many body combinations. Use a {prefix}_ pattern or a smaller source set.')
                codes=self.matching_prefixes(templates)
                if codes:
                    prefixes[key]=codes
                status='' if prefix.lower() in codes else ('other bodies' if codes else 'no matching model')
            else:
                names=self._mapped_models(data,source,key,column,prefix,pattern)
                status='' if any(n in self.names and n not in self.weapon_fx for n in names) else 'no matching model'
            out.append([key,info,status])
        return dict(rows=out,columns=cols,note=note,prefixes=prefixes)

    @staticmethod
    def check_mapping(*fields):
        if any(not isinstance(f,str) or len(f)>L.QUERY_CHARS for f in fields):
            raise ValueError(f'Use at most {L.QUERY_CHARS} characters per search or mapping field.')

    def texture_matches(self,query):
        """Exact filenames and bare resrefs first, then partial names. Read no pixels."""
        self.check_mapping(query)
        query=query.strip().lower()
        exact=[query] if query.endswith(TEXTURE_SUFFIXES) else []
        exact.extend(query+suffix for suffix in TEXTURE_SUFFIXES)
        for name in exact:
            if name in self.files:
                yield name
        for name in self.textures:
            if query in name and name not in exact:
                yield name

    def candidates(self,source,row,column='',prefix='pfh0',pattern='',*,include_fx=False,rows=None):
        source=self.legacy_tables.get(source,source)
        self.check_mapping(column,prefix,pattern)
        names=self._mapped_models(self.rows(source) if rows is None else rows,source,row,column,prefix,pattern)
        if include_fx or not self.weapon_fx:
            return names
        return [n for n in names if n not in self.weapon_fx]

    def _mapped_models(self,rows,source,row,column,prefix,pattern):
        if not source:
            return self.models
        if row not in rows:
            raise ValueError('Choose a row in the selected table')
        r = rows[row]
        if not any(v and v!='****' for v in r.values()):
            return []
        name = self.table_names[source]
        if pattern:
            fields={**r,'row':row,'number':row.zfill(3),'prefix':prefix}
            if not re.fullmatch(r'(?:[a-zA-Z0-9_.-]|\{[a-zA-Z0-9_]+\})+',pattern):
                raise ValueError('Use literal letters, digits, underscores or {field} placeholders')
            if any(fields.get(k) in (None,'','****') for k in re.findall(r'\{(\w+)\}',pattern)):
                return []
            value=re.sub(r'\{(\w+)\}',lambda m:fields[m[1]],pattern)
            if len(value)>L.QUERY_CHARS:
                raise ValueError('Model pattern expands to an oversized resource name.')
            return [value.lower().removesuffix('.mdl')]
        if column:
            value=r.get(column,'')
            return [value.lower().removesuffix('.mdl')] if value and value!='****' else []
        if 'itemclass' in r:
            head=r['itemclass'].lower()+'_'
            if head in ('****_','_'):
                return []
            start=bisect_left(self.models,head)
            end=bisect_left(self.models,head+'\uffff')
            return self.models[start:end]
        if 'modelname' in r:
            return [r['modelname'].lower().removesuffix('.mdl')] if r['modelname'] not in ('','****') else []
        if name.startswith('parts_'):
            part = name[6:-4]
            parts = {'shoulder':['shol','shor'],'hand':['handl','handr'],'foot':['footl','footr'],
                     'forearm':['forel','forer'],'legs':['legl','legr'],'shin':['shinl','shinr'],
                     'bicep':['bicepl','bicepr']}.get(part,[part])
            return [prefix.lower()+'_'+p+row.zfill(3) for p in parts]
        return []


def plt_pixels(data,*,max_pixels=None):
    if data[:8]!=b'PLT V1  ':
        raise ValueError('Expected a PLT V1 texture')
    w,h=struct.unpack_from('<II',data,16)
    if not w or not h or w*h>(L.TEXTURE_PIXELS if max_pixels is None else min(max_pixels,L.TEXTURE_PIXELS)) or len(data)!=24+w*h*2:
        raise ValueError('Invalid PLT dimensions')
    a=np.frombuffer(data,np.uint8,offset=24).reshape(h,w,2)
    if np.any((a[:,:,1]>9)&(a[:,:,0]!=255)):
        raise ValueError('Unknown dye channel in PLT')
    return a


def rgba_pixels(data,ext,*,max_pixels=None):
    if ext=='dds' and not data.startswith(b'DDS '):
        w,h,channels,size=struct.unpack_from('<4I',data)
        if channels not in (3,4) or not w or not h:
            raise ValueError('Unsupported BioWare DDS')
        fourcc=b'DXT5' if channels==4 else b'DXT1'
        header=struct.pack('<4s7I44xII4s20xI16x',b'DDS ',124,0x81007,h,w,size,0,0,32,4,fourcc,0x1000)
        data=header+data[20:]
    with Image.open(io.BytesIO(data),formats=[ext.upper()]) as im:
        if im.width*im.height>(L.TEXTURE_PIXELS if max_pixels is None else min(max_pixels,L.TEXTURE_PIXELS)):
            raise ValueError('Image exceeds the texture or scene pixel limit')
        a=np.array(im.convert('RGBA'))
    return a if ext=='dds' else a[::-1]

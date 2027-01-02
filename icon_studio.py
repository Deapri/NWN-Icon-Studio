"""Run a single-user, loopback-only NWN Icon Studio session."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from itertools import islice
import limits as L
from icon_dyes import colour_list,original_dye_rows,palette_swatches,variants
import json
import os
from pathlib import Path
import secrets
import re
from PIL import Image
from resources import rgba_pixels
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

from resources import Library, ARCHIVES, EXTS
from painter import render,zoom_scale
from studio import DEFAULTS, Scene, run, WEAPON, large_scenes, portable_jobs, diagnostic, preview_icon

HERE=Path(__file__).resolve().parent
PAGES={'/':'studio.html','/manual.html':'manual.html'}


def locations_file():
    """Keep local preferences outside both the distribution and versioned installs."""
    if sys.platform=='win32':
        root=os.environ.get('LOCALAPPDATA')
        base=Path(root) if root else Path.home()/'AppData'/'Local'
        return base/'NWN Icon Studio'/'locations.json'
    if sys.platform=='darwin':
        return Path.home()/'Library'/'Application Support'/'NWN Icon Studio'/'locations.json'
    base=Path(os.environ.get('XDG_CONFIG_HOME',''))
    if not base.is_absolute():
        base=Path.home()/'.config'
    return base/'nwn-icon-studio'/'locations.json'


def read_locations(path):
    """Validate stored paths. The editor requests a scan after startup."""
    if path.is_symlink() or not path.is_file():
        return {}
    with path.open('rb') as f:
        raw=f.read(L.LOCATION_BYTES+1)
    if len(raw)>L.LOCATION_BYTES:
        raise ValueError('Oversized settings')
    data=json.loads(raw.decode('utf-8-sig'))
    if data=={'remember':False}:
        return {'remember':False}
    if not isinstance(data,dict):
        raise ValueError('Expected settings object')
    paths=data.get('paths')
    output=data.get('output','')
    def valid(value):
        return (isinstance(value,str) and bool(value.strip()) and
                not any(ch in value for ch in '\r\n\0') and Path(value).is_absolute())
    if (not isinstance(paths,list) or not 1<=len(paths)<=L.SOURCES or
            not all(map(valid,paths)) or (output!='' and not valid(output))):
        raise ValueError('Invalid saved locations')
    return dict(paths=paths,output=output)


def save_locations(path,paths,output,remember):
    data=dict(paths=paths,output=output) if remember else dict(remember=False)
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    if len(raw)>L.LOCATION_BYTES:
        raise ValueError('Oversized settings')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    # Close before replacing on Windows. A failed write leaves the previous file intact.
    f=tempfile.NamedTemporaryFile(dir=path.parent,delete=False)
    tmp=Path(f.name)
    try:
        with f:
            f.write(raw)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save_colour_list(output,text):
    """Save the editable list under the applied output, keeping earlier saves."""
    if not isinstance(text,str) or not colour_list(text):
        raise ValueError('Enter at least one colour before saving.')
    folder=output/'colour-lists'
    if folder.resolve()!=folder or folder.is_symlink():
        raise ValueError('Use a regular colour-lists folder inside the output folder.')
    folder.mkdir(exist_ok=True)
    stamp=time.strftime('%Y%m%d-%H%M%S')
    for i in range(100):
        suffix=f'-{i+1}' if i else ''
        path=folder/f'icon-colours-{stamp}{suffix}.csv'
        try:
            with path.open('x',encoding='utf8',newline='') as stream:
                stream.write(text)
        except FileExistsError:
            continue
        return path.relative_to(output).as_posix()
    raise ValueError('Could not choose a new list name. Try again in a moment.')


def uri(im):
    if im is None:
        return None
    buf=io.BytesIO()
    im.save(buf,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')


# Table name, icon column and default width in pixels.
ICON_TARGETS={
    'Spells and powers':('spells','iconresref',32),
    'Feats':('feat','icon',32),'Master feats':('masterfeats','icon',32),
    'Actions':('actions','iconresref',32),'Item spells':('iprp_spells','icon',32),
    'Skills':('skills','icon',32),'Classes':('classes','icon',32),
    'Domains':('domains','icon',32),'Effects':('effecticons','icon',32),
    'Traps':('traps','iconresref',64),'Inventory':('baseitems','defaulticon',32)
}

def target_icons(lib,d):
    table,column,_=ICON_TARGETS[d['target']]
    query=d['query'].lower().strip()
    lib.check_mapping(query)
    source=lib.default(table+'.2da')
    found=[]
    for row,r in lib.rows(source).items():
        ref=r.get(column,'').lower()
        label=r.get('label','')
        if not re.fullmatch('[a-z0-9_]{1,16}',ref) or query not in f'{row} {label} {ref}'.lower():
            continue
        matches=[ref+suffix for suffix in ('.tga','.dds','.png') if ref+suffix in lib.files]
        slot=[r.get(k,'') for k in ('invslotwidth','invslotheight')]
        found.append(dict(row=row,label=label[:128],ref=ref,files=matches,slot=slot))
        if len(found)>L.ICON_MATCHES:
            break
    return dict(source=source,rows=found[:L.ICON_MATCHES],more=len(found)>L.ICON_MATCHES)

def icon_art(lib,name):
    ext=name.rpartition('.')[2]
    if ext not in ('tga','png','dds') or name not in lib.files:
        raise ValueError('Choose a scanned TGA, PNG or DDS image.')
    item=lib.files[name][0]
    data=item.read()
    return art_preview(data,ext,item.origin)

ART_INPUTS={ext:ext for ext in ('png','jpeg','webp','dds','tga','bmp','gif','tiff','ico','pcx','qoi','psd')}
ART_INPUTS.update(jpg='jpeg',jfif='jpeg',tif='tiff')
ART_BYTES=2_800_000

def art_preview(data,ext,origin):
    if ext=='dds' and len(data)<20:
        raise ValueError('Incomplete DDS header.')
    pixels=rgba_pixels(data,ext)[::-1]
    image=Image.fromarray(pixels)
    original=image.size
    image.thumbnail((1024,1024),Image.Resampling.LANCZOS)
    return dict(image=uri(image),size=original,origin=origin,bits=data[16] if ext=='tga' else None)

def export_art(d):
    name=d['name']
    if not re.fullmatch('[a-z0-9_]{1,16}',name) or re.fullmatch('con|prn|aux|nul|(?:com|lpt)[0-9]',name):
        raise ValueError('Use 1–16 lowercase letters, digits or underscores and avoid reserved device names.')
    kind=d['target']
    side=ICON_TARGETS[kind][2]
    w,h,bits=d['width'],d['height'],d['bits']
    sizes={(side,side)}
    if kind=='Inventory':
        sizes={(x*32,y*32) for x in (1,2) for y in range(1,6)}
    if kind=='Effects':
        sizes.add((16,16))
    if any(type(v)!=int for v in (w,h,bits)) or (w,h) not in sizes or bits not in (24,32):
        raise ValueError('Unsupported dimensions or colour depth for this icon.')
    raw=base64.b64decode(d['pixels'],validate=True)
    if len(raw)!=w*h*4:
        raise ValueError('Incorrect icon pixel count.')
    im=Image.frombytes('RGBA',(w,h),raw)
    if not im.getbbox():
        raise ValueError('The icon is fully transparent.')
    if bits==24:
        if im.getchannel('A').getextrema()!=(255,255):
            raise ValueError('Flatten on a background colour before exporting RGB.')
        im=im.convert('RGB')
    buf=io.BytesIO()
    im.save(buf,'TGA',compression=None,orientation=-1)
    data=buf.getvalue()
    with Image.open(io.BytesIO(data),formats=['TGA']) as check:
        if (data[2]!=2 or data[16:18]!=bytes([bits,bits-24]) or
                check.size!=im.size or check.tobytes()!=im.tobytes()):
            raise ValueError('TGA validation failed.')
    return data


def browse_sources(location,kind):
    """List one directory for the desktop dialog without reading asset contents."""
    if kind not in ('source','output','files') or not isinstance(location,str):
        raise ValueError('Invalid folder request')
    home=Path.home()
    game=home/'.local/share/Neverwinter Nights'
    if not game.is_dir():
        game=home/'Documents/Neverwinter Nights'
    places=[('Home',home),('NWN',game),('HAKs',game/'hak'),('Override',game/'override'),
            ('Modules',game/'modules'),('Game data',home/'.local/share/Steam/steamapps/common/Neverwinter Nights/data'),
            ('Projects',home/'Projects'),('Downloads',home/'Downloads')]
    drives=getattr(os,'listdrives',None)
    if drives:
        places.extend((drive,Path(drive)) for drive in drives())
    root=Path(location).expanduser() if location else (game if kind!='output' and game.is_dir() else home)
    if not root.is_absolute():
        raise ValueError('Enter an absolute folder path.')
    entries=[]
    allowed=ARCHIVES | EXTS | {'.key'}
    try:
        root=root.resolve(strict=True)
        for child in root.iterdir():
            if any(c in child.name for c in '\r\n'):
                continue
            try:
                if child.is_dir():
                    entries.append((child.name,str(child),None))
                elif kind=='files' and child.suffix.lower() in allowed and child.is_file():
                    entries.append((child.name,str(child),child.stat().st_size))
            except OSError:
                continue
    except (OSError,RuntimeError) as exc:
        raise ValueError('Cannot open that folder. Check the path and permissions.') from exc
    entries.sort(key=lambda row:(row[2] is not None,row[0].casefold()))
    return dict(path=str(root),name=root.name or str(root),parent=str(root.parent),entries=entries,
                places=[(name,str(path)) for name,path in places if path.is_dir()])


def pick(kind):
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk()
    root.withdraw()
    root.attributes('-topmost',True)
    if kind=='files':
        paths=filedialog.askopenfilenames(title='Select archives, tables or loose assets',parent=root)
    else:
        p=filedialog.askdirectory(title='Choose '+kind+' folder',parent=root,mustexist=True)
        paths=[p] if p else []
    print(json.dumps(list(paths)))
    root.destroy()


class Busy(ValueError):
    """A bounded, retryable operation could not start."""


class QueryBudget:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.last=clock()
        self.tokens=L.QUERY_BURST
        self.lock=threading.Lock()

    def take(self):
        with self.lock:
            now=self.clock()
            self.tokens=min(L.QUERY_BURST,self.tokens+(now-self.last)*L.QUERIES_PER_SECOND)
            self.last=now
            if self.tokens<1:
                raise Busy('Too many requests. Wait a moment and try again.')
            self.tokens-=1


class LocalServer(ThreadingHTTPServer):
    """Bound connections before allocating a handler thread or reading headers."""
    def __init__(self,port,handler):
        self.slots=threading.BoundedSemaphore(L.CONNECTIONS)
        super().__init__(('127.0.0.1',port),handler)

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(b'HTTP/1.0 503 Busy\r\nContent-Length: 0\r\n\r\n')
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()


class Workspace:
    def __init__(self,initial,locations=None):
        self.initial=dict(initial)
        self.locations=locations
        self.remember=True
        if locations is not None:
            try:
                saved=read_locations(locations)
            except (OSError,ValueError,RecursionError):
                saved={}
                self.initial['locationWarning']='Could not read saved paths. Choose your sources and output folder again.'
            self.remember=saved.get('remember',True)
            if saved.get('paths') and not any(initial.get(k) for k in ('paths','output','jobs','sourceOrder')):
                self.initial.update(saved)
        self.lib=None
        self.approved={}
        self.pending=None
        self.output=None
        self.picker_lock=threading.Lock()
        self.picker=None
        self.closed=False
        self.version=0
        self.mutex=threading.Lock()
        self.progress=None
        self.stop=threading.Event()

    def library_info(self):
        lib=self.lib
        return dict(n=len(lib.models),version=self.version,resources=len(lib.files),sourceOrder=lib.source_order,
                    paths=lib.paths,output=str(self.output) if self.output else '',
                    duplicates=sum(len(x)>1 for x in lib.files.values()),
                    tables=[dict(name=t.name,source=t.origin) for t in lib.tables])

    def advance(self,i,total):
        self.progress=[i,total]
        return not self.stop.is_set()

    def close(self):
        with self.picker_lock:
            self.closed=True
            if self.picker is not None:
                self.picker.kill()
                self.picker.wait()

    def choose(self,kind):
        if kind not in ('files','source','output'):
            raise ValueError('Unknown picker')
        with self.picker_lock:
            if self.closed or self.picker is not None:
                raise Busy('File chooser unavailable. Close any open chooser first.')
            # The native Tk dialog needs its own main thread on some platforms.
            child=subprocess.Popen([sys.executable,'-E','-s','-B',str(Path(__file__).resolve()),'--pick',kind],
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            self.picker=child
        try:
            try:
                result,_=child.communicate(timeout=L.PICKER_SECONDS)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise ValueError('File chooser timed out. Open it again or paste a path.') from None
            if child.returncode:
                raise ValueError('System picker unavailable here. Paste the path directly into the field.')
            return json.loads(result)
        finally:
            with self.picker_lock:
                self.picker=None

    def review(self,jobs,decision,*,batch=False):
        # Only a response to a warning for this scan can grant approval.
        # Settings and imported recipes never carry that permission.
        if self.pending and decision==self.pending[0]:
            for names in self.pending[1]:
                if len(self.approved)>=L.JOBS:
                    self.approved.pop(next(iter(self.approved)))
                self.approved[names]=True
            self.pending=None
        warnings=large_scenes(self.lib,jobs,self.approved,batch=batch)
        if warnings:
            key=secrets.token_urlsafe(24)
            self.pending=(key,tuple(warnings))
            return dict(review=key,large=[dict(models=names,reason=reason) for names,reason in warnings.items()])
        return None

    def api(self,action,d):
        if action=='browse':
            return browse_sources(d['path'],d['kind'])
        if action=='pick':
            return self.choose(d['kind'])
        if action=='progress':
            return self.progress
        if action=='stop':
            if self.progress:
                self.stop.set()
            return True
        if not self.mutex.acquire(timeout=L.WORK_WAIT_SECONDS):
            raise Busy('Studio is still working. Retry after the current operation finishes.')
        try:
            if action=='init':
                info=dict(artInputs=list(ART_INPUTS),artBytes=ART_BYTES,iconTargets=ICON_TARGETS,defaults=DEFAULTS,limits=L.editor_limits(),remember=self.remember,**self.initial)
                if self.lib is not None:
                    # Refresh reuses the applied scan without invalidating another tab.
                    info['active']=self.library_info()
                    info.update(paths=info['active']['paths'],output=info['active']['output'])
                    info.pop('locationWarning',None)
                return info
            if action=='scan':
                output=d.get('output','').strip()
                destination=Path(output).expanduser().resolve() if output else None
                if destination is not None and not destination.is_dir():
                    raise ValueError('Select an existing output folder.')
                lib=Library(d['paths'])
                self.output=destination
                self.lib=lib
                self.approved.clear()
                self.pending=None
                self.version+=1
                result=self.library_info()
                # Only the editor's explicit Apply & scan writes the settings file.
                # Rescan, command-line launches and recipes never update it on their own.
                if isinstance(d.get('remember'),bool):
                    self.remember=d['remember']
                    if self.locations is not None:
                        try:
                            save_locations(self.locations,result['paths'],result['output'],self.remember)
                        except (OSError,ValueError):
                            result['locationWarning']='Scan complete. Could not update saved paths. Previous settings may still be on disk.'
                return result
            if action=='art-import':
                ext=ART_INPUTS.get(d['ext'])
                if not ext:
                    raise ValueError('Unsupported image type. Try a PNG copy.')
                data=base64.b64decode(d['data'],validate=True)
                if len(data)>ART_BYTES:
                    raise ValueError('Choose an image up to 2.8 MB.')
                if ext=='psd' and (len(data)<26 or data[:6]!=b'8BPS\x00\x01' or
                        data[22:26]!=b'\x00\x08\x00\x03' or int.from_bytes(data[12:14],'big') not in (3,4)):
                    raise ValueError('Choose an 8-bit RGB Photoshop composite or export a PNG copy.')
                note={'gif':'first frame','tiff':'first page','psd':'saved composite','ico':'largest icon'}.get(ext)
                origin='Local file · '+ext.upper()+(' · '+note if note else '')
                try:
                    return art_preview(data,ext,origin)
                except (OSError,SyntaxError,KeyError,IndexError) as exc:
                    raise ValueError('Cannot decode this image. Try a flattened PNG copy.') from exc
            if action=='art-export':
                data=export_art(d)
                if not d.get('output'):
                    return dict(download=base64.b64encode(data).decode())
                if self.version!=d.get('version') or not self.output or str(self.output)!=d['output']:
                    raise ValueError('Check the output folder and scan again.')
                dest=Path(tempfile.mkdtemp(prefix='icon-run-',dir=self.output))
                file=dest/(d['name']+'.tga')
                with file.open('xb') as stream:
                    stream.write(data)
                return dict(path=dest.name+'/'+file.name)
            lib=self.lib
            if lib is None or self.version!=d.get('version'):
                raise ValueError('Sources changed. Scan them again.')
            if action=='art-rows':
                return target_icons(lib,d)
            if action=='art-image':
                return icon_art(lib,d['name'])
            if action=='palette':
                return palette_swatches(lib,d.get('material'))
            if action in ('find','icons','range'):
                lib.check_mapping(d.get('query',''),d.get('filter',''))
            if action=='rows':
                return lib.row_options(d['table'],d.get('column',''),d.get('prefix','pfh0'),d.get('pattern',''))
            if action=='find':
                if d['table'] and d['row']=='':
                    return dict(matches=[],total=0,values={},fx={},fxCount=0)
                names=lib.candidates(d['table'],d['row'],d['column'],d['prefix'],d['pattern'],include_fx=True)
                query=d['filter'].lower()
                matches=[]
                effects={}
                total=fx_count=0
                for name in names:
                    if query not in name:
                        continue
                    if name in lib.weapon_fx:
                        fx_count+=1
                        if not d.get('showFX'):
                            continue
                        if total<L.MATCHES:
                            effects[name]=lib.weapon_fx[name]
                    total+=1
                    if total<=L.MATCHES:
                        matches.append([name,name in lib.names])
                return dict(matches=matches,total=total,fx=effects,fxCount=fx_count,
                            values=lib.rows(d['table']).get(d['row'],{}))
            if action=='range':
                if not d['table']:
                    raise ValueError('Select a 2DA before queuing a range.')
                start,end=int(d['start']),int(d['end'])
                if start<0 or end<start or (not d.get('availableOnly') and end-start>=L.JOBS):
                    raise ValueError(f'Choose an ascending range of at most {L.JOBS} rows')
                todo=[]
                missing=[]
                seen=set()
                if d.get('availableOnly'):
                    options=lib.row_options(d['table'],d['column'],d['prefix'],d['pattern'])
                    allowed={k for k,_,reason in options['rows'] if not reason}
                    if d['start'] not in allowed or d['end'] not in allowed:
                        raise ValueError('Choose available endpoints in the selected 2DA.')
                    keys=sorted((k for k in allowed if k.isdecimal() and start<=int(k)<=end),key=int)
                    if len(keys)>L.JOBS:
                        raise ValueError(f'Choose up to {L.JOBS} available rows.')
                else:
                    keys=map(str,range(start,end+1))
                data=lib.rows(d['table'])
                query=d['filter'].lower()
                for row in keys:
                    if row not in data:
                        missing.append(row)
                        continue
                    names=lib.candidates(d['table'],row,d['column'],d['prefix'],d['pattern'],rows=data)
                    if not names:
                        missing.append(row)
                    for n in names:
                        if n not in lib.names:
                            missing.append(n)
                        elif n not in seen and query in n:
                            todo.append([n,row])
                            seen.add(n)
                        if len(todo)>L.JOBS:
                            raise ValueError(f'More than {L.JOBS} matches. Narrow the name filter or range.')
                return dict(todo=todo,missing=missing)
            if action=='set':
                m=WEAPON.match(d['model'])
                if not m:
                    raise ValueError('Select a weapon with a _b_, _m_ or _t_ segment.')
                wanted=[m[1]+'_'+k+'_'+m[3] for k in 'bmt']
                return dict(found=[n for n in wanted if n in lib.names],missing=[n for n in wanted if n not in lib.names])
            if action=='icons':
                query=d['query'].strip()
                names=lib.texture_matches(query) if query else (n for n in lib.textures if n.startswith('i'))
                return list(islice(names,L.ICON_MATCHES))
            if action=='textures':
                names=list(islice(lib.texture_matches(d['query']),L.ICON_MATCHES+1))
                matches=[]
                for name in names[:L.ICON_MATCHES]:
                    copies=lib.files[name]
                    active=copies[0]
                    source=active.origin.removesuffix(' · '+name)
                    if not active.offset:
                        source+=' · Loose file'
                    matches.append(dict(name=name,source=source,copies=len(copies)))
                return dict(matches=matches,more=len(names)>L.ICON_MATCHES)
            if action=='recipe':
                return dict(sourceOrder=lib.source_order,jobs=portable_jobs(lib,d['jobs'],d.get('sourceOrder')))
            if action in ('model','preview'):
                job=portable_jobs(lib,[d])[0]
                warning=self.review([job],d.get('decision'))
                if warning:
                    return warning
                scene=Scene(lib,job['models'],job['settings'])
                view=None
                if action=='model' or (scene.flat is None and d.get('includeModel')):
                    if scene.flat is not None:
                        raise ValueError('Choose a 3D model for the live view.')
                    view=render(scene.meshes,scene.cfg,scene.size,model_view=True)
                    if action=='model':
                        return dict(model=uri(view.image),zoomScale=zoom_scale(scene.meshes,scene.cfg,scene.size,view.frame))
                art=scene.paint()
                icons=[]
                for _,original in scene.originals():
                    thumb=original.copy()
                    thumb.thumbnail((256,256))
                    icons.append(uri(thumb))
                samples=[]
                problem=scene.missing_dye_problem()
                if not problem:
                    try:
                        for info,img in variants(scene,art,preview=L.SWATCHES):
                            samples.append(dict(info,image=uri(img)))
                    except ValueError as exc:
                        problem=str(exc)
                report=scene.report(art)
                if scene.flat is None:
                    report['zoomScale']=zoom_scale(scene.meshes,scene.cfg,scene.size,art.frame)
                raw=base64.b64encode(scene.base_pixels.tobytes()).decode('ascii') if report['canPLT'] else None
                icon,fmt=preview_icon(art,scene.cfg['format'])
                return dict(model=uri(view.image) if view else None,image=uri(icon),previewFormat=fmt,
                            dyeRows=original_dye_rows(scene,report['originals']),
                            original=icons[0] if icons else None,otherOriginals=icons[1:],
                            report=report,samples=samples,problem=problem,base=raw,signature=scene.signature)
            if action in ('export','save-list'):
                if not self.output or not d.get('output','').strip() or Path(d['output']).expanduser().resolve()!=self.output:
                    raise ValueError('Choose an output folder in Sources & output and click Apply & scan.')
                if action=='save-list':
                    return dict(path=save_colour_list(self.output,d.get('colourList')))
                self.stop.clear()
                try:
                    jobs=portable_jobs(lib,d['jobs'],d.get('sourceOrder'))
                    warning=self.review(jobs,d.get('decision'),batch=True)
                    if warning:
                        return warning
                    return run(lib,jobs,str(self.output),self.advance)
                finally:
                    self.progress=None
            raise ValueError('Unknown operation')
        finally:
            self.mutex.release()


class DesktopSession:
    """Track live editor connections, independently of tab focus or JS timers."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.deadline=clock()+L.STARTUP_SECONDS
        self.lock=threading.Lock()
        self.editors=self.exports=0
        self.closed=threading.Event()

    def enter(self,editor):
        with self.lock:
            if self.closed.is_set():
                return False
            if editor:
                if self.editors>=L.EDITORS:
                    return False
                self.editors+=1
            else:
                self.exports+=1
            return True

    def leave(self,editor):
        with self.lock:
            if editor:
                self.editors-=1
                if not self.editors:
                    self.deadline=self.clock()+L.RECONNECT_SECONDS
            else:
                self.exports-=1

    def expired(self):
        with self.lock:
            if not (self.editors or self.exports) and self.clock()>=self.deadline:
                self.closed.set()
            return self.closed.is_set()


def serve(initial,port,launch,launcher=False):
    token=secrets.token_urlsafe(32)
    nonce=secrets.token_urlsafe(24)
    budget=QueryBudget()
    progress_budget=QueryBudget()
    large_requests=threading.BoundedSemaphore(L.LARGE_REQUESTS)
    session=DesktopSession() if launcher else None
    workspace=Workspace(dict(initial,desktop=launcher),locations_file())
    class Handler(BaseHTTPRequestHandler):
        timeout=L.SOCKET_SECONDS
        def log_message(self,*args):
            pass
        def write(self,payload,code=200,typ='application/json'):
            self.send_response(code)
            self.send_header('Content-Type',typ+'; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(payload)))
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'; style-src 'unsafe-inline'; script-src 'nonce-"+nonce+"'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(payload)
        def do_GET(self):
            page=PAGES.get(self.path)
            if self.headers.get('Host')!=host or page is None:
                return self.send_error(404)
            html=(HERE/page).read_text(encoding='utf8')
            if page=='studio.html':
                html=html.replace('PAGE_NONCE',nonce)
            self.write(html.encode(),typ='text/html')
        def do_POST(self):
            if self.headers.get('Host')!=host or self.headers.get('Origin')!=origin or not secrets.compare_digest(self.headers.get('X-Studio','').encode(),token.encode()):
                return self.send_error(403)
            if self.path!='/stop':
                try:
                    limiter=progress_budget if self.path=='/progress' else budget
                    limiter.take()
                except Busy as exc:
                    return self.write(json.dumps({'error':str(exc)}).encode(),429)
            if session and self.path=='/session':
                return self.track_editor()
            exporting=session is not None and self.path in ('/export','/save-list','/art-export')
            if exporting and not session.enter(editor=False):
                return self.send_error(503)
            try:
                if self.path in ('/scan','/model','/preview','/export','/recipe','/save-list','/art-export','/art-image','/art-rows','/art-import'):
                    if not large_requests.acquire(blocking=False):
                        return self.write(b'{"error":"Studio is busy. Retry after the current operation."}',429)
                    try:
                        self.dispatch(L.RECIPE_BYTES if self.path=='/recipe' else L.REQUEST_BYTES)
                    finally:
                        large_requests.release()
                else:
                    self.dispatch(L.SEARCH_BYTES)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                pass
            finally:
                if exporting:
                    session.leave(editor=False)
        def track_editor(self):
            if not session.enter(editor=True):
                return self.send_error(503)
            try:
                self.send_response(200)
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.end_headers()
                while not session.closed.is_set():
                    self.wfile.write(b'.')
                    session.closed.wait(2)
            except OSError:
                pass  # Closing the tab, including a browser crash, breaks this pipe.
            finally:
                session.leave(editor=True)
        def dispatch(self,limit):
            try:
                n=int(self.headers.get('Content-Length',0))
                if not 0<n<=limit or 'Transfer-Encoding' in self.headers:
                    return self.write(b'{"error":"Request too large or missing a size. Use a smaller selection."}',413)
                body=self.rfile.read(n)
                if len(body)!=n:
                    raise ValueError('Request cut short')
                data=json.loads(body)
                if not isinstance(data,dict):
                    raise ValueError('Expected a JSON object')
                result=workspace.api(self.path[1:],data)
                if self.path=='/export' and 'results' in result:
                    result['path']=Path(result['path']).name
                    # Full input lists and settings already live in report.json.
                    result['whiteFallbacks']=sum(bool(r.get('missingTextures')) for r in result['results'])
                    result['results']=[{k:r[k] for k in ('models','colours','category','error') if k in r}
                                       for r in result['results']]
                payload=json.dumps(result,allow_nan=False).encode()
            except Busy as exc:
                return self.write(json.dumps({'error':str(exc)}).encode(),429)
            except Exception as exc:
                return self.write(json.dumps({'error':diagnostic(exc) or type(exc).__name__}).encode(),400)
            self.write(payload)
    with LocalServer(port,Handler) as server:
        host='127.0.0.1:'+str(server.server_port)
        origin='http://'+host
        launch_url=origin+'/#'+token
        if launcher:
            # The desktop launcher owns the input pipe. Closing it also stops
            # the server if the launcher quits unexpectedly.
            def watch_launcher():
                try:
                    os.read(sys.stdin.fileno(),1)
                finally:
                    session.closed.set()
            threading.Thread(target=watch_launcher,daemon=True).start()
            print(launch_url,flush=True)
        else:
            print('NWN Icon Studio   '+launch_url+'   •   Ctrl+C to stop',flush=True)
        if launch and not launcher:
            webbrowser.open(launch_url)
        try:
            if session:
                server.timeout=0.5
                while not session.expired():
                    server.handle_request()
            else:
                server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            workspace.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',action='append',help='Folder, HAK, ERF, MOD or file. Repeat in priority order.')
    p.add_argument('--output',default='')
    p.add_argument('--profile',type=Path,help='Open a saved job list or report')
    p.add_argument('--no-browser',action='store_true')
    p.add_argument('--launcher',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--port',type=int,default=0)
    p.add_argument('--allow-large-models',action='store_true',help='Accept large models for this command-line export within safety limits')
    p.add_argument('--run',action='store_true',help='Run profile from the terminal and exit')
    p.add_argument('--pick',choices=['source','output','files'],help=argparse.SUPPRESS)
    a=p.parse_args()
    if a.pick:
        pick(a.pick)
        return
    profile={}
    if a.profile:
        with a.profile.open('rb') as f:
            raw=f.read(L.RECIPE_BYTES+1)
        if len(raw)>L.RECIPE_BYTES:
            p.error('Recipe too large. Save a smaller queue.')
        profile=json.loads(raw)
        if not isinstance(profile,dict) or not isinstance(profile.get('jobs',[]),list) or len(profile.get('jobs',[]))>L.JOBS:
            p.error(f'Choose a recipe with at most {L.JOBS} jobs.')
        del raw
    initial=dict(paths=a.source or profile.get('sources',[]),output=a.output or profile.get('output',''),jobs=profile.get('jobs',[]),sourceOrder=profile.get('sourceOrder'))
    if a.run:
        if not a.output:
            p.error('--run requires an explicit --output folder')
        if not initial['paths']:
            p.error('Specify --source for each local source in recipe order.')
        try:
            lib=Library(initial['paths'])
            jobs=portable_jobs(lib,initial['jobs'],initial['sourceOrder'])
            if not a.allow_large_models:
                warnings=large_scenes(lib,jobs,batch=True)
                if warnings:
                    for names,reason in warnings.items():
                        print(' + '.join(names)+' — '+reason,file=sys.stderr)
                    p.error('Review these models, then add --allow-large-models to continue.')
            result=run(lib,jobs,a.output)
        except (ValueError,OSError) as exc:
            p.error(diagnostic(exc))
        print(result['path'])
        for item in result['results']:
            if item.get('missingTextures'):
                print(item['folder']+' · Missing textures rendered in opaque white · '+', '.join(item['missingTextures']),file=sys.stderr)
        errors=[x['error'] for x in result['results'] if 'error' in x]
        for msg in errors:
            print(msg,file=sys.stderr)
        return int(bool(errors))
    serve(initial,a.port,not a.no_browser,a.launcher)


if __name__=='__main__':
    sys.exit(main())

"""Shared scene and export implementation for the desktop browser and CLI."""
import json
import hashlib
import tempfile
import limits as L
import re
import math
from pathlib import Path

import numpy as np
from PIL import Image,ImageDraw,ImageFont

from resources import TEXTURE_SUFFIXES,plt_pixels,rgba_pixels
from models import GeometryBudget,ModelLimit,ModelReadError,parse,attach
from icon_dyes import visible_slots,export_variants,export_sheets,ICON_SIZES,ARMOUR_SLOTS,from_rgba,paint_slots
from painter import Art,render,camera,colorize,encode_plt,pair,DYES,STYLES

PART = re.compile(r'^(p([fm])[a-z]\d+)_([a-z]+)(\d+)$')
WEAPON = re.compile(r'^(w[a-z0-9]+)_([bmt])_(\d+)$')
SLOTS = {'chest':'torso','pelvis':'pelvis','belt':'belt','neck':'neck','shol':'lshoulder','shor':'rshoulder',
         'bicepl':'lbicep','bicepr':'rbicep','forel':'lforearm','forer':'rforearm','handl':'lhand',
         'handr':'rhand','legl':'lthigh','legr':'rthigh','shinl':'lshin','shinr':'rshin','footl':'lfoot','footr':'rfoot'}
DEFAULTS=dict(style='Illustrated',width=100,sleeves=0,view='Front',yaw=0,pitch=0,roll=0,orbit=None,zoom=100,x=0,y=0,exposure=100,
              shine=100,light=-40,ink=100,samples=4,twoSided=False,cutoff=100,dyes=DYES,size='Auto',
              nui=False,colourList='',listSlot='',convertSlot='',iconFile='',paint=None,texture='',robeTable='',ignoreRules=False,match=False,fixed=None,split=False,format='PNG',stem='')
BOUNDS={'width':(40,400),'sleeves':(-45,45),'yaw':(-180,180),'pitch':(-180,180),'roll':(-180,180),'zoom':(5,500),'x':(-256,256),
        'y':(-256,256),'exposure':(10,300),'shine':(0,240),'light':(-180,180),'ink':(0,150),
        'samples':(1,8),'cutoff':(1,255)}
class EmptyModel(ValueError):
    pass


# A neutral diffuse sample still receives normal model lighting. Keep it
# separate from source pixels so it cannot acquire a dye slot or file hash.
MISSING_WHITE=np.full((1,1,4),255,dtype=np.uint8)
MISSING_WHITE.setflags(write=False)


def check_orbit(orbit):
    """Keep the saved camera rotation rigid and the three dial readings editable."""
    if orbit is None:
        return
    if not isinstance(orbit,dict) or set(orbit)!={'q','angles'}:
        raise ValueError('Invalid camera rotation')
    q,angles=orbit['q'],orbit['angles']
    if (not isinstance(q,list) or len(q)!=4 or
            not all(type(v) in (float,int) and -1<=v<=1 for v in q) or
            not math.isclose(math.hypot(*q),1,abs_tol=1e-9)):
        raise ValueError('Invalid camera rotation')
    if (not isinstance(angles,list) or len(angles)!=3 or
            not all(type(v) is int and -180<=v<=180 for v in angles)):
        raise ValueError('Invalid camera angles')


def validate(opts):
    c={**DEFAULTS,**opts}
    check_orbit(c['orbit'])
    c.pop('referenceBox',None)
    if c['convertSlot']!='':
        c['convertSlot']=int(c['convertSlot'])
        if c['convertSlot'] not in ARMOUR_SLOTS:
            raise ValueError('Choose an armour dye slot from 2 to 7')
    for key,(a,b) in BOUNDS.items():
        # The editor displays whole percentages of the starting scale. Its
        # equivalent multiplier of a rotated silhouette's fit may be fractional.
        if key=='zoom':
            if type(c[key]) not in (int,float) or not a<=c[key]<=b:
                raise ValueError(f'zoom must be from {a} to {b}')
        elif not isinstance(c[key],int) or not a<=c[key]<=b:
            raise ValueError(f'{key} must be an integer from {a} to {b}')
    if len(c['dyes'])!=10 or not all(re.fullmatch(r'#[0-9a-fA-F]{6}',s) for s in c['dyes']):
        raise ValueError('Specify ten dye colors')
    fixed=c['fixed']
    if fixed is not None and (not isinstance(fixed,(tuple,list)) or len(fixed) not in (3,6) or
                              not all(isinstance(x,(int,float)) and abs(x)<1e7 for x in fixed) or fixed[0]<=0):
        raise ValueError('Invalid locked camera')
    if c['style'] not in STYLES or c['format'] not in ['PNG','PLT','DDS']:
        raise ValueError('Unsupported preset')
    if c['stem'] and not re.fullmatch('[a-zA-Z0-9_-]{1,64}',c['stem']):
        raise ValueError('Use letters, numbers, _ or - for output name')
    return c


def icon_name(n):
    m=PART.match(n)
    if m:
        return 'ip'+m[2]+'_'+m[3]+m[4]
    return 'i'+n


class ModelPlan:
    """Use the same robe visibility and skeleton rules for warnings and loading."""
    def __init__(self,lib,names,c):
        self.clothes={}
        self.hidden=[]
        self.notes=[]
        self.robe_table=None
        self.body=None
        if not names or len(names)>L.PARTS or len(names)!=len(set(names)):
            raise ValueError(f'Select 1–{L.PARTS} distinct models per scene')
        for n in names:
            if n not in lib.names:
                raise ValueError('Model not found in current sources: '+n)
            match=PART.match(n)
            if match:
                if match[3] in self.clothes:
                    raise ValueError('Choose just one model per clothing slot')
                self.clothes[match[3]]=match
        robe=self.clothes.get('robe')
        row={}
        if robe:
            lookup=c.get('links',{}).get(robe[0],{}).get('table','')
            chosen=lookup if lookup.lower().endswith('parts_robe.2da') else ''
            source=c['robeTable'] or chosen or lib.default('parts_robe.2da')
            if source:
                row=lib.rows(source).get(str(int(robe[4])),{})
                self.robe_table=next(t for t in lib.tables if t.origin==source)
            if not any(col.startswith('hide') for col in row):
                self.notes.append('No visibility rules for this robe. Check the selected 2DA.')
            if c['ignoreRules']:
                self.notes.append('Robe rules bypassed for comparison.')
        if len(names)>1 and self.clothes:
            bodies={m[1] for m in self.clothes.values()}
            if len(bodies)>1:
                raise ValueError('Use one body prefix per outfit')
            body=next(iter(bodies))
            if body in lib.names:
                self.body=body
        self.visible=[]
        order=sorted(names,key=lambda n:0 if robe and n==robe[0] else 1)
        for n in order:
            m=PART.match(n)
            if m and m[3]!='robe' and not c['ignoreRules'] and row.get('hide'+m[3])=='1':
                self.hidden.append(n)
                continue
            self.visible.append(n)
        self.models=tuple(([self.body] if self.body else [])+self.visible)


def parse_model(key,data,*,notes=None,**options):
    repeated=set()
    try:
        result=parse(data,repeated=repeated,**options)
        if notes is not None and repeated:
            names=', '.join(sorted(repeated)[:5])+(' …' if len(repeated)>5 else '')
            notes.append(f'{key} reuses node names ({names}). Studio kept each node separately.')
        return result
    except ModelReadError as exc:
        raise ModelReadError(f'{key} could not be read. {exc}') from exc
    except ModelLimit as exc:
        raise ModelLimit(f'{key} exceeds a safety limit. {exc}') from exc


def portable_jobs(lib,jobs,source_order=None):
    """Translate legacy table identifiers only against known, selected sources."""
    if source_order is not None and source_order!=lib.source_order:
        raise ValueError('Select the sources in the same order as the recipe, then reopen it.')
    if not isinstance(jobs,list) or len(jobs)>L.JOBS:
        raise ValueError(f'Choose up to {L.JOBS} jobs.')
    def mapped(opts,allowed):
        clean={k:v for k,v in opts.items() if k in allowed}
        for key in ('table','robeTable'):
            if clean.get(key):
                name=lib.legacy_tables.get(clean[key],clean[key])
                if name not in lib.table_names:
                    raise ValueError('A linked 2DA is missing. Check the selected sources and their order.')
                clean[key]=name
        return clean
    fields={'table','row','prefix','column','pattern'}
    result=[]
    for job in jobs:
        if not isinstance(job,dict) or not isinstance(job.get('settings'),dict) or not isinstance(job.get('models'),list):
            raise ValueError('Each job needs a model list and settings.')
        opts=job['settings']
        check_orbit(opts.get('orbit'))
        config=mapped(opts,DEFAULTS.keys()|fields)
        if 'links' in opts:
            config['links']={name:mapped(link,fields) for name,link in opts['links'].items() if name in job['models']}
        result.append(dict(models=job['models'],settings=config))
    return result


def model_warning(lib,models):
    """Check indexed byte lengths before reading any model in this scene."""
    refs=[lib.files[name+'.mdl'][0] for name in models]
    for ref in refs:
        if ref.length>L.MODEL_BYTES:
            raise ModelLimit(f'{ref.name} is {ref.length/L.MiB:.2f} MiB. The file limit is {L.MODEL_BYTES/L.MiB:g} MiB.')
    size=sum(ref.length for ref in refs)
    if size>L.WARN_MODEL_BYTES:
        return f'{size/L.MiB:.2f} MiB of model data (warning above {L.WARN_MODEL_BYTES/L.MiB:g} MiB)'
    total=GeometryBudget()
    for ref in refs:
        if ref not in lib.model_counts:
            counts=GeometryBudget()
            parse_model(ref.name,ref.read(),budget=counts,measure=True)
            if len(lib.model_counts)>=L.MEASURED_MODELS:
                lib.model_counts.popitem(last=False)
            lib.model_counts[ref]=counts
        counts=lib.model_counts[ref]
        lib.model_counts.move_to_end(ref)
        total.consume(**vars(counts))
    if total.triangles>L.WARN_TRIANGLES or total.vertices>L.WARN_VERTICES:
        return f'{total.triangles:,} triangles and {total.vertices:,} vertices (warning above {L.WARN_TRIANGLES:,} triangles or {L.WARN_VERTICES:,} vertices)'
    return ''


def large_scenes(lib,jobs,approved=(),*,batch=False):
    warnings={}
    for job in jobs:
        if not job['models']:
            continue
        try:
            plan=ModelPlan(lib,job['models'],validate(job['settings']))
            if plan.models in approved or plan.models in warnings:
                continue
            reason=model_warning(lib,plan.models)
            if reason:
                warnings[plan.models]=reason
        except (ValueError,KeyError,OSError,TypeError,IndexError):
            if not batch:
                raise
            # The regular batch path records individual job errors without
            # preventing valid jobs from exporting.
    return warnings


class Scene:
    def __init__(self,lib,names,settings):
        self.lib=lib
        self.names=names
        self.cfg=c=validate(settings)
        self.used={}
        self.notes=[]
        self.hidden=[]
        self.meshes=[]
        self.missing_textures={}
        self.images={}
        self.image_bytes=0
        self.materials={}
        self.anchors={}
        self.clothes={}
        self._originals=None
        self.flat=None
        if c['iconFile']:
            if names:
                raise ValueError('Choose either a flat inventory icon or a model.')
            key=c['iconFile'].strip().lower()
            ext=key.split('.')[-1]
            if ext not in ('tga','dds','png','plt'):
                raise ValueError('Use a DDS, TGA, PNG or PLT icon filename')
            data=self.fetch(key)
            a=(plt_pixels(data,max_pixels=L.REFERENCE_PIXELS) if ext=='plt' else rgba_pixels(data,ext,max_pixels=L.REFERENCE_PIXELS))[::-1]
            self.size=a.shape[1],a.shape[0]
            if self.size not in ICON_SIZES:
                raise ValueError('Expected icon dimensions of 32×32, 64×64, 64×96 or 64×128.')
            self.triangles=0
            self.stem=c['stem'] or key.rsplit('.',1)[0]
            self._originals=[self.original_icon(key,a,None)]
            if ext!='plt' and c['convertSlot']!='':
                a=from_rgba(a,c['convertSlot'],c['cutoff'])
            self.flat=a
            self.notes.append('Original icon size and orientation. Camera and lighting do not apply.')
            return
        plan=ModelPlan(lib,names,c)
        self.clothes=plan.clothes
        self.hidden=plan.hidden
        self.notes.extend(plan.notes)
        if plan.robe_table:
            self.record(plan.robe_table)
        self.size={'Auto':(64,128) if self.clothes else (64,64),'64×128':(64,128),
                   '64×64':(64,64),'128×128':(128,128),'128×256':(128,256)}[c['size']]
        self.stem=c['stem'] or (icon_name(names[0]) if len(names)==1 else 'assembly')
        budget=GeometryBudget()
        if plan.body:
            key=plan.body+'.mdl'
            self.anchors.update(parse_model(key,self.fetch(key),budget=budget,notes=self.notes)[1])
        for n in plan.visible:
            m=PART.match(n)
            key=n+'.mdl'
            meshes,anchors=parse_model(key,self.fetch(key),budget=budget,notes=self.notes)
            if n in lib.weapon_fx:
                note=f'{n} is a weapon effect. {lib.weapon_fx[n]}.'
                if not meshes and len(names)==1:
                    raise EmptyModel(note+' No static geometry to render.')
                self.notes.append(note)
            if m and m[3]=='robe':
                self.anchors.update(anchors)
            elif m and len(names)>1:
                key=SLOTS.get(m[3],m[3])+'_g'
                if key not in self.anchors:
                    raise ValueError(f'No {key} attachment. Include {m[1]}.mdl or render this piece alone.')
                for mesh in meshes:
                    mesh.points=attach(mesh.points,self.anchors[key])
            if not meshes:
                self.notes.append(n+' has no visible mesh.')
            for mesh in meshes:
                mesh.part=n
                mesh.texture=self.texture(mesh,n)
                self.meshes.append(mesh)
        if not self.meshes:
            raise EmptyModel('No visible meshes. This may be an intentional empty part.')
        for name,uses in self.missing_textures.items():
            targets=', '.join(sorted(uses))
            self.notes.append(f'Missing texture “{name}”. Using opaque white on {targets}.')
        if c['sleeves']:
            posed=False
            for mesh in self.meshes:
                if mesh.arms is None:
                    continue
                original=mesh.points.copy()
                for side,bone in enumerate(('lbicep_g','rbicep_g')):
                    if bone not in self.anchors or not np.any(mesh.arms[:,side]):
                        continue
                    pivot=self.anchors[bone][:3,3]
                    theta=np.deg2rad(c['sleeves'])*(1 if side else -1)
                    x,z=np.cos(theta),np.sin(theta)
                    rotation=np.array([[x,0,z],[0,1,0],[-z,0,x]])
                    delta=(original-pivot)@(rotation-np.eye(3)).T
                    mesh.points+=delta*mesh.arms[:,side,None]
                    posed=True
            self.notes.append('Sleeves posed for illustration only.' if posed else 'No compatible ASCII sleeve weights. Pose unchanged.')
        self.triangles=sum(len(m.faces) for m in self.meshes)
        for model,link in c.get('links',{}).items():
            if model not in names:
                continue
            table=link['table']
            candidates=lib.candidates(table,link['row'],link['column'],link['prefix'],link['pattern'],include_fx=True)
            if model not in candidates:
                raise ValueError(f'{model} no longer matches the chosen 2DA row. Reselect the model.')
            self.record(next(t for t in lib.tables if t.origin==table))
        if c['match'] and not c['fixed']:
            if len(names)!=1:
                raise ValueError('Match existing framing is for one model. Lock that frame before assembling.')
            ref=self.existing(record=True)
            if ref is None or ref.size!=self.size or not ref.getbbox():
                raise ValueError('No existing nonempty icon at this canvas size. Turn off Match existing framing.')
            c['referenceBox']=ref.getbbox()
        if c.get('table'):
            source=c['table']
            if c.get('row') not in lib.rows(source):
                raise ValueError('Selected source table row no longer exists')
            self.record(next(t for t in lib.tables if t.origin==source))

    def record(self,ref,data=None):
        if ref.origin not in self.used:
            if data is None:
                data=ref.read()
            self.used[ref.origin]={'sha256':hashlib.sha256(data).hexdigest(),
                                   'alternatives':[x.origin for x in self.lib.files[ref.name] if x!=ref]}

    def fetch(self,key):
        if key not in self.lib.files:
            raise ValueError('Missing resource '+key)
        ref=self.lib.files[key][0]
        data=ref.read()
        self.record(ref,data)
        return data

    def texture(self,mesh,n):
        c=self.cfg
        name=mesh.bitmap
        if c['texture']:
            name=c['texture'].strip().lower()
            if not name.endswith(TEXTURE_SUFFIXES):
                raise ValueError('Texture must include .plt, .dds, .tga or .png')
            key=name if name in self.lib.files else None
        elif PART.match(n) and n+'.plt' in self.lib.files:
            key=n+'.plt'
        else:
            for mat in (mesh.material,name):
                if mat and mat+'.mtr' in self.lib.files:
                    if mat not in self.materials:
                        mtr=self.fetch(mat+'.mtr').decode('latin1').lower()
                        slot=re.search(r'(?m)^[ \t]*texture0\s+([^\s/]+)',mtr)
                        self.materials[mat]=slot[1] if slot and slot[1]!='null' else None
                    name=self.materials[mat] or name
                    break
            if name in ('','null','****'):
                msg=mesh.name+' uses untextured diffuse color.'
                self.notes.append(msg)
                pixels=np.uint8([[list(np.clip(np.array(mesh.diffuse)*255,0,255))+[255]]])
                return pixels if c['convertSlot']=='' else from_rgba(pixels,c['convertSlot'],c['cutoff'])
            key=next((name+t for t in TEXTURE_SUFFIXES if name+t in self.lib.files),None)
        if key is None:
            target=n if mesh.name==n else f'{n} / {mesh.name}'
            self.missing_textures.setdefault(name,set()).add(target)
            return MISSING_WHITE
        if key not in self.images:
            data=self.fetch(key)
            remaining=L.SCENE_IMAGE_BYTES-self.image_bytes
            if key.endswith('.plt'):
                pixels=plt_pixels(data,max_pixels=remaining//2)
            else:
                pixels=rgba_pixels(data,key.split('.')[-1],max_pixels=remaining//4)
            if c['convertSlot']!='' and pixels.shape[2]==4:
                pixels=from_rgba(pixels,c['convertSlot'],c['cutoff'])
                self.notes.append(f'{key} assigned to icon slot {c["convertSlot"]}.')
            self.image_bytes+=pixels.nbytes
            self.images[key]=pixels
        return self.images[key]

    def original_icon(self,key,pixels,model):
        # Inspect the actual source, before conversion, painting or resampling.
        plt=pixels if pixels.shape[2]==2 else None
        info=dict(file=key,model=model,source=self.lib.files[key][0].origin,
                  format=key.rsplit('.',1)[1].upper(),size=list(pixels.shape[1::-1]),
                  slots=visible_slots(plt,self.cfg['dyes']))
        image=colorize(plt,self.cfg['dyes']) if plt is not None else Image.fromarray(pixels)
        return info,image

    def originals(self):
        if self._originals is None:
            self._originals=[]
            for model in self.names:
                name=icon_name(model)
                for ext in ('plt','dds','png','tga'):
                    key=name+'.'+ext
                    if key not in self.lib.files:
                        continue
                    try:
                        data=self.lib.files[key][0].read()
                        pixels=(plt_pixels(data,max_pixels=L.REFERENCE_PIXELS) if ext=='plt' else rgba_pixels(data,ext,max_pixels=L.REFERENCE_PIXELS))[::-1]
                        self._originals.append(self.original_icon(key,pixels,model))
                        break
                    except Exception as exc:
                        self.notes.append(f'Cannot preview {key}: {diagnostic(exc)}')
        return self._originals

    def existing(self,record=False):
        originals=self.originals()
        if not originals:
            return None
        info,image=originals[0]
        if record:
            self.fetch(info['file'])
        return image.copy()

    def paint(self):
        if self.flat is not None:
            a=self.flat
            dyeable=a.shape[2]==2
            im=colorize(a,self.cfg['dyes']) if dyeable else Image.fromarray(a)
            if not im.getbbox():
                raise EmptyModel('Icon is fully transparent at the chosen threshold.')
            art=Art(im,a if dyeable else None,False,None)
        else:
            art=render(self.meshes,self.cfg,self.size)
        self.base_pixels=art.plt
        # A saved painting belongs to the resolved icon. Keep its data intact
        # for a rescan, without applying it to the white diagnostic surface.
        self.signature=None if self.missing_textures else paint_slots(art,self.cfg,self.names)
        return art

    def missing_dye_problem(self):
        c=self.cfg
        if self.missing_textures and (c['paint'] or c['format']=='PLT' or c['nui'] or c['colourList'].strip()):
            names=', '.join(self.missing_textures)
            return f'Restore {names} before using dye layers. The white fallback has no dye slots.'
        return ''

    def report(self,art):
        originals=[info for info,_ in self.originals()]
        channels=[s['name'] for s in visible_slots(art.plt,self.cfg['dyes']) if s['kind']=='material']
        return dict(models=self.names,hidden=self.hidden,notes=self.notes,triangles=self.triangles,
                    missingTextures=list(self.missing_textures),
                    originals=originals,channels=channels,
                    size=self.size,frame=art.frame,canPLT=art.plt is not None and self.size in ICON_SIZES,clipped=art.clipped,dyeable=art.plt is not None,
                    inputs=self.used,name=self.stem,settings=self.cfg)


def decoded_dds(data):
    """Display the top mip in the same orientation as the inventory icon."""
    return Image.fromarray(rgba_pixels(data,'dds')[::-1])


def preview_icon(art,fmt):
    # The PNG and the tinted PLT already have their output pixels. Only DDS
    # needs a compression round trip. Keep the source for swatches and paint.
    if fmt=='DDS' and art.image.size==(64,64):
        data,_=pair(art.image)
        return decoded_dds(data),'DDS'
    if fmt=='PLT' and art.plt is not None and art.image.size in ICON_SIZES:
        return art.image,'PLT'
    return art.image,'PNG'


def export_art(target,stem,art,fmt):
    if art.clipped:
        raise ValueError('Geometry falls outside the canvas. Reduce zoom or adjust placement.')
    if not re.fullmatch('[a-zA-Z0-9_-]{1,64}',stem):
        raise ValueError('Invalid filename. Set the output name explicitly.')
    if fmt!='PNG' and len(stem)>16:
        raise ValueError('NWN resource names must fit 16 characters.')
    if fmt=='PLT':
        if art.plt is None or art.image.size not in ICON_SIZES:
            raise ValueError('Choose an icon dye slot or PLT source and a 32×32, 64×64, 64×96 or 64×128 canvas.')
        assets={'plt':encode_plt(art.plt)}
    elif fmt=='DDS':
        dds,tga=pair(art.image)
        assets={'dds':dds,'tga':tga}
    else:
        assets={}
    png=target/(stem+'.png')
    if png.exists():
        raise ValueError('Duplicate output name '+stem)
    art.image.save(png)
    for ext,data in assets.items():
        (target/(stem+'.'+ext)).write_bytes(data)


def sheet(items,path):
    cols=min(6,len(items))
    if not cols:
        return
    cell=max(164,max(im.height for _,im in items)+36)
    im=Image.new('RGB',(cols*178,math.ceil(len(items)/cols)*cell),'#152025')
    draw=ImageDraw.Draw(im)
    font=ImageFont.load_default(size=12)
    for i,(label,img) in enumerate(items):
        x=i%cols*178
        y=i//cols*cell
        draw.rounded_rectangle((x+4,y+4,x+173,y+cell-4),6,fill='#233138')
        im.paste(img,(x+(178-img.width)//2,y+(cell-20-img.height)//2),img)
        draw.text((x+89,y+cell-17),label[:24],fill='#eee2c9',font=font,anchor='mm')
    im.save(path)


def diagnostic(exc):
    # OS messages can embed full source and output paths.
    return (exc.strerror or 'File operation failed') if isinstance(exc,OSError) else str(exc)


def export_job(lib,job,stage):
    """Release geometry and source buffers before starting the next scene."""
    scene=Scene(lib,job['models'],job['settings'])
    problem=scene.missing_dye_problem()
    if problem:
        raise ValueError(problem)
    art=scene.paint()
    fmt=scene.cfg['format']
    pending=[(scene.stem,art)]
    if scene.cfg['split'] and len(scene.names)>1:
        cam=camera(scene.meshes,scene.cfg,*scene.size)
        for n in scene.names:
            meshes=[m for m in scene.meshes if m.part==n]
            if meshes:
                pending.append((icon_name(n),render(meshes,scene.cfg,scene.size,cam)))
    stage.mkdir()
    for stem,part in pending:
        export_art(stage,stem,part,fmt)
    colours=export_variants(stage,scene,art,sheet)
    if scene.cfg["nui"]:
        export_sheets(stage,scene,art)
    encoder='Pillow' if fmt=='DDS' else fmt
    result=dict(scene.report(art),colours=colours,encoder=encoder,folder=stage.name,outputs=[p.name for p in sorted(stage.iterdir())])
    decoded=art.image
    if fmt=='DDS':
        decoded=decoded_dds((stage/(scene.stem+'.dds')).read_bytes())
    if fmt=='PLT':
        decoded=colorize(plt_pixels((stage/(scene.stem+'.plt')).read_bytes())[::-1],scene.cfg['dyes'])
    return result,(scene.stem,decoded)


def run(lib,jobs,output,progress=None):
    if not output.strip() or not Path(output).expanduser().is_dir():
        raise ValueError('Select an existing output folder')
    if not isinstance(jobs,list) or not 1<=len(jobs)<=L.JOBS:
        raise ValueError(f'Choose 1–{L.JOBS} jobs per run')
    jobs=portable_jobs(lib,jobs)
    results=[]
    thumbnails=[]
    target=Path(tempfile.mkdtemp(prefix='icon-run-',dir=Path(output).expanduser().resolve()))
    for i,job in enumerate(jobs,1):
        if progress and not progress(i,len(jobs)):
            break
        stage=target/f'{i:03d}'
        try:
            result,thumb=export_job(lib,job,stage)
            results.append(result)
            thumbnails.append(thumb)
        except Exception as exc:
            if stage.exists():
                stage.rename(target/(stage.name+'-incomplete'))
            category=('empty' if isinstance(exc,EmptyModel)
                      else 'safety limit' if isinstance(exc,ModelLimit) else 'model read' if isinstance(exc,ModelReadError) else 'error')
            results.append(dict(models=job.get('models',[]),category=category,error=diagnostic(exc)))
    sheet(thumbnails,target/'review.png')
    report={'sourceOrder':lib.source_order,'results':results,'jobs':jobs,'cancelled':len(results)<len(jobs)}
    with (target/'report.json').open('w',encoding='utf8') as stream:
        json.dump(report,stream,indent=2)
    return dict(path=str(target),results=results,cancelled=report['cancelled'])

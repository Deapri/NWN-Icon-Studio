"""Icon-only dye assignments. Never export a model texture or change a source."""
import hashlib
import limits as L
import numpy as np

from painter import colorize

ICON_SIZES={(32,32),(64,64),(64,96),(64,128)}
ARMOUR_SLOTS=(2,3,4,5,6,7)
SWATCH_MIDTONE=175


def from_rgba(pixels,slot,cutoff):
    if slot not in ARMOUR_SLOTS:
        raise ValueError('Select a metal, cloth or leather slot for fixed-colour art.')
    # Linear combination of the original byte values follows the part pipeline.
    # Work in strips so large source textures do not require a float copy.
    out=np.empty((*pixels.shape[:2],2),dtype=np.uint8)
    for start in range(0,len(out),128):
        block=pixels[start:start+128]
        visible=block[:,:,3]>=cutoff
        intensity=np.rint(block[:,:,:3]@np.array([.2126,.7152,.0722]))
        dest=out[start:start+128]
        dest[:,:,0]=np.where(visible,np.minimum(254,intensity),255)
        dest[:,:,1]=np.where(visible,slot,0)
    return out


def signature(a,models,source):
    digest=hashlib.sha256(repr((a.shape,list(models),source)).encode())
    digest.update(a.tobytes())
    return digest.hexdigest()


def paint_slots(art,settings,models):
    change=settings.get('paint')
    if art.plt is None:
        if change:
            raise ValueError('Select the original conversion channel or clear painted slots.')
        return None
    a=art.plt
    sig=signature(a,models,settings.get('iconFile',''))
    if change:
        if change.get('signature')!=sig:
            raise ValueError('Icon changed. Restore the original settings or clear painted slots before exporting.')
        if settings.get('split') and len(models)>1:
            raise ValueError('Paint applies to the assembled image. Turn off separate parts or clear the painting.')
        if art.image.size not in ICON_SIZES:
            raise ValueError('Choose a supported icon size for painting.')
        a=a.copy()
        for index,slot in change['pixels'].items():
            index=int(index)
            if not 0<=index<len(a)*a.shape[1] or slot not in ARMOUR_SLOTS:
                raise ValueError('Invalid painted pixel or dye slot.')
            y,x=divmod(index,a.shape[1])
            if a[y,x,0]!=255:
                a[y,x,1]=slot
        art.plt=a
        art.image=colorize(a,settings['dyes'])
    return sig


SLOT_NAMES=('Skin','Hair','Metal 1','Metal 2','Cloth 1','Cloth 2','Leather 1','Leather 2','Tattoo 1','Tattoo 2')
PALETTES=('skin','hair','armor','armor','cloth','cloth','leath','leath','tattoo','tattoo')


def palette_name(slot):
    return 'pal_'+PALETTES[slot]+'01.tga'


def visible_slots(plt,dyes):
    """Count only non-transparent pixels, keeping preview tints separate from PLT data."""
    if plt is None:
        return []
    visible=plt[:,:,0]!=255
    counts=np.bincount(plt[:,:,1][visible],minlength=len(SLOT_NAMES))
    return [dict(slot=k,name=SLOT_NAMES[k],kind='material' if k in ARMOUR_SLOTS else 'body',
                 palette=palette_name(k),pixels=int(count),previewHex=dyes[k])
            for k,count in enumerate(counts) if count]


def dye_masks(art):
    if art.plt is None or art.image.size not in ICON_SIZES:
        raise ValueError('Choose a dyeable inventory icon. Assign a slot for fixed colours first.')
    values,channels=art.plt.transpose(2,0,1)
    masks={slot:(channels==slot)&(values<255) for slot in ARMOUR_SLOTS}
    used={k:v for k,v in masks.items() if v.any()}
    if not used:
        raise ValueError('No armour channels in this icon.')
    return values,used


def decode_palette(data,slot):
    from resources import rgba_pixels
    rows=rgba_pixels(data,'tga',max_pixels=256*256)[::-1].copy()
    if rows.shape[1]!=256 or not 1<=len(rows)<=256:
        raise ValueError('Expected 256 intensity columns and up to 256 rows in '+palette_name(slot))
    # Legacy metal palette alpha blends the tint over grey. Icon coverage
    # comes from the PLT mask, never from material shininess.
    if PALETTES[slot]=='armor':
        alpha=rows[:,:,3:4].astype(float)/255
        rows[:,:,:3]=np.rint(alpha*rows[:,:,:3]+(1-alpha)*[150,150,155])
    rows[:,:,3]=255
    return rows


def palette_resource(lib,slot):
    name=palette_name(slot)
    if name not in lib.files:
        raise ValueError('Add '+name+' to your sources or use hex colours.')
    return lib.files[name][0]


def palette_rows(scene,slot):
    name=palette_resource(scene.lib,slot).name
    key=('palette',name)
    if key not in scene.images:
        scene.images[key]=decode_palette(scene.fetch(name),slot)
    return scene.images[key]


def palette_swatches(lib,material):
    """Preview both slots from the same source and row order as icon exports."""
    slot=next((k for k in ARMOUR_SLOTS if SLOT_NAMES[k].rsplit(' ',1)[0]==material),None)
    if slot is None:
        raise ValueError('Choose Metal, Cloth or Leather.')
    ref=palette_resource(lib,slot)
    rows=decode_palette(ref.read(),slot)
    samples=rows[:,[80,SWATCH_MIDTONE,220],:3]
    return dict(source=ref.origin,swatches=[['#'+rgb.tobytes().hex() for rgb in row] for row in samples])


def original_dye_rows(scene,originals):
    """Match the displayed preview tints to chart midtones. PLTs store no dye row."""
    matches={}
    unavailable=set()
    for icon in originals:
        for slot in icon['slots']:
            k=slot['slot']
            if k in matches or slot['palette'] in unavailable:
                continue
            try:
                rows=palette_rows(scene,k)
            except Exception:
                # An optional missing or unreadable chart must not hide the icon.
                unavailable.add(slot['palette'])
                continue
            rgb=list(bytes.fromhex(slot['previewHex'][1:]))
            distance=((rows[:,SWATCH_MIDTONE,:3].astype(np.int32)-rgb)**2).sum(axis=1)
            best=int(distance.argmin())
            matches[k]=dict(row=best,exact=bool(distance[best]==0))
    return matches


def colour_list(text,slot=''):
    import re
    if len(text.encode('utf8'))>L.COLOUR_BYTES:
        raise ValueError(f'Use a colour list of up to {L.COLOUR_BYTES//1024} KiB.')
    result=[]
    if slot!='' and int(slot) not in ARMOUR_SLOTS:
        raise ValueError('Choose a valid dye channel.')
    for i,line in enumerate(text.lstrip('\ufeff').splitlines(),1):
        if not line.strip():
            continue
        cells=[c.strip() for c in line.replace('\t',',').split(',')]
        if len(cells)==1:
            cells=[cells[0] if slot=='' or k==int(slot) else '' for k in ARMOUR_SLOTS]
        if len(cells)!=6 or not any(cells):
            raise ValueError(f'Line {i} needs one colour or six comma-separated fields.')
        for c in cells:
            if c and not (re.fullmatch(r'#[a-fA-F0-9]{6}',c) or
                          (re.fullmatch('[0-9]{1,3}',c) and int(c)<=255)):
                raise ValueError(f'Line {i} needs palette numbers 0–255 or #RRGGBB.')
        result.append((i,cells))
        if len(result)>L.COLOURS:
            raise ValueError(f'Use at most {L.COLOURS} colour combinations per scene.')
    return result


def variants(scene,art,*,preview=None):
    from PIL import Image
    rows=colour_list(scene.cfg['colourList'],scene.cfg['listSlot'])
    if not rows:
        return
    values,masks=dye_masks(art)
    for index,(line,cells) in enumerate(rows,1):
        # Still validate every requested row, even when only the first few are displayed.
        pixels=np.array(art.image) if preview is None or index<=preview else None
        applied={}
        for k,mask in masks.items():
            spec=cells[k-2]
            if not spec:
                continue
            if not spec.startswith('#'):
                table=palette_rows(scene,k)
                if int(spec)>=len(table):
                    raise ValueError(f'Line {line}, {SLOT_NAMES[k]} has palette rows 0–{len(table)-1}.')
            applied[SLOT_NAMES[k]]=spec
            if pixels is None:
                continue
            shade=values[mask]
            if spec.startswith('#'):
                rgb=np.array(list(bytes.fromhex(spec[1:])))
                pixels[mask,:3]=np.clip(rgb*(shade[:,None]/175.),0,255)
            else:
                pixels[mask]=table[int(spec),shade]
        if not applied:
            raise ValueError(f'Line {line} only targets channels absent from this icon.')
        # Keep conventional short resource names intact where possible.
        prefix=scene.stem if len(scene.stem)<=12 else scene.stem[:7]+'_'+hashlib.sha256(scene.stem.encode()).hexdigest()[:4]
        yield dict(name=f'{prefix}_{index:03}',line=line,colours=applied),Image.fromarray(pixels) if pixels is not None else None


def export_variants(folder,scene,art,make_sheet):
    import json
    out=folder/'colours'
    items=[]
    mapping=[]
    for info,img in variants(scene,art):
        out.mkdir(exist_ok=True)
        img.save(out/(info['name']+'.png'))
        img.save(out/(info['name']+'.tga'),compression='tga_rle',orientation=-1)
        items.append((info['name'],img))
        mapping.append(info)
    if items:
        make_sheet(items,out/'review.png')
        (out/'colours.json').write_text(json.dumps(mapping,indent=2),encoding='utf8')
    return len(items)


def export_sheets(folder,scene,art):
    """Local proof of concept for layered drawing. Only used armour channels incur a sheet."""
    import json
    from pathlib import Path
    from PIL import Image
    values,used=dye_masks(art)
    channels=art.plt[:,:,1]
    w,h=art.image.size
    out=folder/'nui'
    out.mkdir()
    layout={'tile':[w,h],'columns':16,'rows':16,'origin':'top left in preview','layers':[]}
    prefix='ic'+hashlib.sha256(scene.stem.encode()).hexdigest()[:10]
    base=np.array(art.image)
    base[np.isin(channels,ARMOUR_SLOTS)]=0
    for slot in [None,*used]:
        if slot is None:
            if not base[:,:,3].any():
                continue
            image=Image.fromarray(base)
            label='Fixed'
            palette=None
        else:
            palette=palette_name(slot)
            rows=palette_rows(scene,slot)
            sheet=np.zeros((h*16,w*16,4),np.uint8)
            mask=used[slot]
            y,x=np.nonzero(mask)
            shade=values[mask]
            for row in range(len(rows)):
                sheet[y+h*(row//16),x+w*(row%16)]=rows[row,shade]
            image=Image.fromarray(sheet)
            label=SLOT_NAMES[slot]
        stem=prefix+('_base' if slot is None else '_'+str(slot))
        image.save(out/(stem+'.tga'),compression='tga_rle',orientation=-1)
        image.save(out/(stem+'.png'))
        layout['layers'].append(dict(resref=stem,slot=slot,channel=label,palette=palette,count=len(rows) if slot else 1))
    (out/'layout.json').write_text(json.dumps(layout,indent=2),encoding='utf8')
    page=Path(__file__).with_name('layers.html').read_text(encoding='utf8')
    (out/'review.html').write_text(page.replace('LAYOUT_JSON',json.dumps(layout)),encoding='utf8')

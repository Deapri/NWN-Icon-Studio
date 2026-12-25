"""Orthographic CPU rasterizer. Render all pieces in the same frame before downsampling."""
from dataclasses import dataclass
import io
import limits as L
import struct

import numpy as np
from PIL import Image, ImageFilter
from models import transform

DYES = ['#e9b394','#855031','#c3d1dd','#eabc74','#4fa5a4',
        '#edc487','#709fae','#995936','#ac8568','#d68854']
STYLES = {'Illustrated':(0.76,0.68,0.32),'Soft':(0.92,0.35,0.16),'Faceted':(0.12,0.50,0.28),
          'Texture':(0,0,0)}


def colorize(a,dyes):
    colors=np.array([list(bytes.fromhex(c.lstrip('#'))) for c in dyes],float)
    v=a[:,:,0]
    rgb=colors[np.minimum(a[:,:,1],9)]*(v[:,:,None]/175.)
    return Image.fromarray(np.dstack((rgb.clip(0,255),255*(v!=255))).astype('uint8'))


def encode_plt(a):
    h,w=a.shape[:2]
    return b'PLT V1  '+struct.pack('<4I',10,0,w,h)+a[::-1].tobytes()


def pair(im):
    if im.size!=(64,64):
        raise ValueError('This BioWare DDS preset needs a 64×64 image')
    data=bytearray(struct.pack('<IIIIf',64,64,4,4096,1.0))
    data.extend(pillow_dxt5(im))
    stub=io.BytesIO()
    Image.new('RGBA',(1,1),'white').save(stub,format='TGA',compression='tga_rle',orientation=-1)
    return bytes(data),stub.getvalue()


def pillow_dxt5(im):
    data=bytearray()
    im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    for side in (64,32,16,8,4,2,1):
        buf=io.BytesIO()
        im.resize((side,side),Image.Resampling.LANCZOS).save(buf,format='DDS',pixel_format='DXT5')
        raw=buf.getvalue()
        if raw[84:88]!=b'DXT5' or len(raw)!=128+max(4,side)**2:
            raise ValueError('DXT5 encoder unavailable. Install Pillow 12 or newer.')
        data.extend(raw[128:])
    return data


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-9)


def camera_matrix(cfg):
    # Keep the original preset/recipe projection, including the blade width.
    basis={'Front':[[-1,0,0],[0,0,1],[0,1,0]],'Blade':[[0,0,1],[0,1,0],[-1,0,0]],
           'Top':[[1,0,0],[0,1,0],[0,0,1]]}[cfg['view']]
    y,t,r=np.deg2rad([cfg['yaw'],cfg['pitch'],cfg['roll']])
    a,b=np.cos(y),np.sin(y)
    c,d=np.cos(t),np.sin(t)
    e,f=np.cos(r),np.sin(r)
    mat=np.array([[e,f,0],[-f,e,0],[0,0,1]])@np.array([[1,0,0],[0,c,-d],[0,d,c]])@np.array([[a,0,b],[0,1,0],[-b,0,a]])@basis
    mat=np.array([[e,f,0],[-f,e,0],[0,0,1]])@np.diag([cfg['width']/100.,1,1])@np.array([[e,-f,0],[f,e,0],[0,0,1]])@mat
    # A new move acts on what is already in the view, after all model transforms.
    if cfg.get('orbit'):
        mat=transform((0,0,0),cfg['orbit']['q'],quat=True)[:3,:3]@mat
    return mat


def camera(meshes,cfg,w,h):
    mat=camera_matrix(cfg)
    fixed=cfg.get('fixed')
    if fixed and len(fixed)==6:
        # Keep the same point of the whole assembly under the same pixel, even
        # when rendering a single component or a model with a distant origin.
        ppm,x,y,*pivot=fixed
        mid=mat@pivot
        return mat,ppm,x-mid[0]*ppm,y+mid[1]*ppm,tuple(fixed)
    v=np.vstack([m.points[np.unique(m.faces)]@mat.T for m in meshes])
    lo,hi=v.min(0),v.max(0)
    mid=(lo+hi)/2
    pivot=np.linalg.solve(mat,mid)
    if fixed:
        # Legacy locks stored the screen position of the model's origin.
        ppm,cx,cy=fixed
        x,y=cx+mid[0]*ppm,cy-mid[1]*ppm
    else:
        width,height=np.maximum(hi-lo,1e-7)[:2]
        left,top,right,bottom=cfg.get('referenceBox') or (3,3,w-3,h-3)
        ppm=min((right-left)/width,(bottom-top)/height)*(cfg['zoom']/100.)
        x,y=(left+right)/2+cfg['x'],(top+bottom)/2+cfg['y']
        cx,cy=x-mid[0]*ppm,y+mid[1]*ppm
    return mat,ppm,cx,cy,tuple(map(float,(ppm,x,y,*pivot)))


def zoom_scale(meshes,cfg,size,frame):
    """Convert a percentage of the current fit to a percentage of the starting fit."""
    if not cfg.get('orbit') and not cfg.get('fixed'):
        return 1.
    start={**cfg,'orbit':None,'fixed':None,'zoom':100}
    base=camera(meshes,start,*size)[1]
    return float(frame[0]*100/(base*cfg['zoom']))


@dataclass
class Art:
    image: Image.Image
    plt: object
    clipped: bool
    frame: tuple


def render(meshes,cfg,size,cam=None,*,model_view=False):
    w,h=size
    # The positioning view draws only the textured model. The separate icon
    # pass applies output sampling, outlines and dye layers after idle.
    ss=256//max(w,h) if model_view else cfg['samples']
    W,H=w*ss,h*ss
    zbuf=np.full((H,W),-np.inf)
    canvas=np.zeros((H,W,3),float)
    layers=np.zeros((H,W),np.uint8)
    is_plt=not model_view and all(m.texture.shape[2]==2 for m in meshes)
    palette=np.array([list(bytes.fromhex(c[1:])) for c in cfg['dyes']])
    mat,ppm,cx,cy,frame=cam if cam is not None else camera(meshes,cfg,w,h)
    smooth,ink,spec=STYLES[cfg['style']]
    ink=ink*cfg['ink']/100
    spec*=cfg['shine']/100
    az=np.deg2rad(cfg['light'])
    light=unit(np.array([np.sin(az),np.cos(az),.92]))
    half=unit(light+[0,0,1])
    clipped=False
    remaining=L.RASTER_PIXELS
    for mesh in meshes:
        tex=mesh.texture
        v=mesh.points@mat.T
        f=mesh.faces
        edges=v[f[:,1:]]-v[f[:,0,None]]
        fn=unit(np.cross(edges[:,0],edges[:,1]))
        normals=np.zeros_like(v)
        for j in range(3):
            np.add.at(normals,f[:,j],fn)
        normals=unit(normals)
        pts=np.stack(((cx+v[:,0]*ppm)*ss,(cy-v[:,1]*ppm)*ss,v[:,2]),axis=1)
        tris=pts[f]
        mn=tris[:,:,:2].min(1)
        mx=tris[:,:,:2].max(1)
        clipped |= bool((mn<0).any() or (mx>[W,H]).any())
        lo=np.floor(np.clip(mn,0,[W,H])).astype(int)
        hi=np.ceil(np.clip(mx,0,[W,H])).astype(int)
        ds=tris[:,1:,:2]-tris[:,:1,:2]
        dets=ds[:,0,0]*ds[:,1,1]-ds[:,1,0]*ds[:,0,1]
        pick=np.abs(dets)>1e-7 if cfg['twoSided'] else dets < -1e-7
        th,tw=tex.shape[:2]
        selected=np.flatnonzero(pick & (hi>lo).all(1))
        remaining-=int(np.prod(hi[selected]-lo[selected],axis=1,dtype=np.int64).sum())
        if remaining<0:
            raise ValueError('Render too complex. Reduce sampling, zoom or the number of parts.')
        for k in selected:
            tri=tris[k]
            x0,top=lo[k]
            x1,bottom=hi[k]
            (dx,dy),(ex,ey)=ds[k]
            X=np.arange(x0,x1)+.5-tri[0,0]
            # Keep temporary shading arrays small even for a full-canvas triangle.
            step=max(1,L.RASTER_BLOCK_PIXELS//(x1-x0))
            for y0 in range(top,bottom,step):
                y1=min(bottom,y0+step)
                Y=np.arange(y0,y1)[:,None]+.5-tri[0,1]
                u=(X*ey-Y*ex)/dets[k]
                q=(Y*dx-X*dy)/dets[k]
                j,i=np.nonzero((u>=-1e-8)&(q>=-1e-8)&(u+q<=1.00000001))
                if not len(i):
                    continue
                u,q=u[j,i],q[j,i]
                x,y=x0+i,y0+j
                weights=np.stack((1-u-q,u,q),1)
                z=weights@tri[:,2]
                keep=z>zbuf[y,x]
                if not keep.any():
                    continue
                x,y,z,weights=x[keep],y[keep],z[keep],weights[keep]
                ij=np.floor(weights@mesh.uv[k]*[tw,th]).astype(int)
                sample=tex[ij[:,1]%th,ij[:,0]%tw]
                if tex.shape[2]==2:
                    ok=sample[:,0]!=255
                    layer=sample[:,1]
                    diffuse=sample[:,:1].astype(float)
                    if not is_plt:
                        diffuse=diffuse*palette[np.minimum(layer,9)]/175
                    metal=np.isin(layer,[2,3])
                else:
                    ok=sample[:,3]>=cfg['cutoff']
                    diffuse=sample[:,:3].astype(float)
                    metal=np.ones(len(x),bool)
                if cfg['style']!='Texture':
                    normal=unit(smooth*(weights@normals[f[k]])+(1-smooth)*fn[k])
                    normal[normal[:,2]<0]*=-1
                    direct=np.maximum(0,normal@light)
                    gloss=np.maximum(0,normal@half)**12
                    rim=(1-normal[:,2])**3
                    lift=.66+.62*direct+.11*rim
                    shine=spec*(np.where(metal,210,52)*gloss+45*rim)
                    diffuse=(diffuse/255)**.87*255*lift[:,None]+shine[:,None]
                zbuf[y[ok],x[ok]]=z[ok]
                canvas[y[ok],x[ok]]=diffuse[ok]*cfg['exposure']/100
                if is_plt:
                    layers[y[ok],x[ok]]=layer[ok]
    visible=np.isfinite(zbuf)
    if model_view:
        rgba=np.dstack((canvas.clip(0,255),visible*255)).astype('uint8')
        return Art(Image.fromarray(rgba),None,clipped,frame)
    if not visible.any():
        raise ValueError('No visible pixels. Check camera, cutout threshold and two-sided rendering.')
    if ink:
        mask=Image.fromarray(visible.astype('uint8')*255)
        edge=np.array(mask.filter(ImageFilter.MinFilter(2*max(1,round(.68*ss))+1)))==0
        canvas[edge]*=max(0,1-ink)
    def blocks(a):
        return a.reshape(h,ss,w,ss,-1).transpose(0,2,1,3,4).reshape(h,w,ss*ss,-1)
    count=blocks(visible)[:,:,:,0].sum(2)
    coverage=count/ss**2
    rgb=blocks(canvas).sum(2)/np.maximum(1,count)[:,:,None]
    plt=None
    if is_plt:
        layer=blocks(layers)[:,:,:,0]
        valid=blocks(visible)[:,:,:,0]
        channel=np.argmax(np.stack([((layer==k)&valid).sum(2) for k in range(10)],2),2)
        val=np.where(coverage>=.4,np.rint(rgb[:,:,0]).clip(0,254),255)
        plt=np.stack((val,np.where(val==255,0,channel)),2).astype(np.uint8)
        im=colorize(plt,cfg['dyes'])
    else:
        im=Image.fromarray(np.dstack((rgb.clip(0,255),np.rint(coverage*255))).astype(np.uint8))
    if not im.getbbox():
        raise ValueError('Nothing survives downsampling at this size.')
    return Art(im,plt,clipped,frame)

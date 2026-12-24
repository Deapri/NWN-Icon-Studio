"""NWN static geometry, animation-free default transforms."""
import limits as L
import re
import struct
from dataclasses import dataclass
import numpy as np

@dataclass
class Mesh:
    name: str
    points: np.ndarray
    faces: np.ndarray
    uv: np.ndarray
    bitmap: str
    material: str
    diffuse: tuple
    texture: object = None
    part: str = ''
    arms: object = None


def transform(position, rotation, scale=1, quat=False):
    x,y,z,t = rotation
    if not quat:
        x,y,z=np.array([x,y,z])*np.sin(t/2)
        t=np.cos(t/2)
    k=np.array([[0,-z,y],[z,0,-x],[-y,x,0]])
    m=np.eye(4)
    m[:3,:3]=scale*(np.eye(3)+2*(t*k+k@k))
    m[:3,3]=position
    return m


def attach(v,m):
    return v@m[:3,:3].T+m[:3,3]


class ModelLimit(ValueError):
    """A supported operation would exceed an operating limit."""


class ModelReadError(ValueError):
    """A specific problem with the data consumed by the static reader."""


@dataclass
class GeometryBudget:
    nodes: int = 0
    triangles: int = 0
    vertices: int = 0
    controllers: int = 0

    def consume(self,*,nodes=0,triangles=0,vertices=0,controllers=0):
        self.nodes+=nodes
        self.triangles+=triangles
        self.vertices+=vertices
        self.controllers+=controllers
        if self.triangles>L.TRIANGLES:
            raise ModelLimit(f'Scene exceeds the {L.TRIANGLES:,} triangle limit')
        if self.nodes>L.NODES or self.vertices>L.VERTICES or self.controllers>L.CONTROLLERS:
            raise ModelLimit('Scene exceeds model complexity limits. Try fewer parts.')


def binary(data,features,budget,measure):
    u=lambda p:struct.unpack_from('<I',data,p)[0]
    h=lambda p:struct.unpack_from('<H',data,p)[0]
    text=lambda p:data[p:p+64].partition(b'\0')[0].decode('latin1').lower()
    if len(data)<12:
        raise ModelReadError('Incomplete binary MDL header')
    raw=12+u(4)
    end=raw+u(8)
    if end>len(data) or raw<240:
        raise ValueError('Truncated binary MDL')
    seen=set()
    pending=[(12+u(84),np.eye(4))]
    while pending:
        p,parent=pending.pop()
        if p in seen or p<12 or p+112>raw:
            raise ValueError('Invalid MDL hierarchy')
        seen.add(p)
        name=text(p+32)
        flags=u(p+108)
        if features is not None:
            if flags&4:
                features.add('emitter')
            if flags&16:
                features.add('reference')
        offsets=12+u(p+84)
        base=12+u(p+96)
        if u(p+88) and offsets+12*u(p+88)>raw:
            raise ModelReadError(f'{name} controller records extend past the model data')
        budget.consume(nodes=1,controllers=u(p+88))
        controllers={8:(0,0,0),20:(0,0,0,1),36:(1,)}
        for i in range(0 if measure else u(p+88)):
            loc=offsets+i*12
            key=u(loc)
            if key in controllers and h(loc+4)>0:
                count=len(controllers[key])
                if data[loc+10]==count:
                    at=base+h(loc+8)*4
                    if at+count*4>raw:
                        raise ModelReadError(f'{name} controller values extend past the model data')
                    controllers[key]=struct.unpack_from('<%df'%count,data,at)
        mat=None if measure else parent@transform(controllers[8],controllers[20],controllers[36][0],True)
        mesh=None
        drawable=flags&32 and not flags&512
        if drawable and p+568>raw:
            raise ModelReadError(f'Incomplete mesh header for {name}')
        if drawable and u(p+220) and u(p+124):
            nv,nf=h(p+560),u(p+124)
            vertices=raw+u(p+556)
            records=12+u(p+120)
            uv_start=raw+u(p+564)
            mapped=h(p+562) and u(p+564)!=0xffffffff
            if not nv or vertices+nv*12>end:
                raise ModelReadError(f'{name} has missing or incomplete vertex data')
            if records+nf*32>raw:
                raise ModelReadError(f'{name} face records extend past the model data')
            if mapped and uv_start+nv*8>end:
                raise ModelReadError(f'{name} has incomplete texture coordinates')
            budget.consume(vertices=nv,triangles=nf)
            if not measure:
                points=np.frombuffer(data,'<f4',nv*3,vertices).reshape(nv,3)
                faces=np.ndarray((nf,3),'<u2',data,records+26,(32,2)).astype(int)
                if faces.max()>=nv:
                    raise ModelReadError(f'{name} uses vertex {faces.max()} but has only {nv} vertices')
                uv=(np.frombuffer(data,'<f4',nv*2,uv_start).reshape(nv,2)[faces]
                    if mapped else np.zeros((nf,3,2)))
                mesh=Mesh(name,attach(points,mat),faces,uv,text(p+232),'',struct.unpack_from('<3f',data,p+184))
        yield name,mat,mesh
        children=u(p+76)
        if children and 12+u(p+72)+children*4>raw:
            raise ModelReadError(f'{name} child records extend past the model data')
        if children+len(pending)+budget.nodes>L.NODES:
            raise ModelLimit('Scene exceeds the node limit')
        for j in reversed(range(children)):
            pending.append((12+u(12+u(p+72)+j*4),mat))


def node_blocks(data):
    # Only the default pose is relevant. Never silently drop a partial node.
    start=None
    for m in re.finditer(rb'(?im)^[ \t]*(node|endnode|newanim)\b',data):
        marker=m[1].lower()
        if marker==b'newanim':
            break
        if marker==b'node':
            if start is not None:
                raise ModelReadError('Missing endnode before the next node')
            start=m.start()
        elif start is not None:
            yield data[start:m.start()].decode('latin1').lower()
            start=None
    if start is not None:
        raise ModelReadError('Missing endnode at the end of the static model')


def ascii_model(data,features,budget,measure):
    nodes=[]
    by_name={}
    for block in node_blocks(data):
        budget.consume(nodes=1)
        if measure:
            # Read declarations without building a list of every vertex and face.
            lines=[m[0].partition('#')[0].split() for m in re.finditer(
                r'(?m)^[ \t]*(?:node|verts|faces|tverts)\b[^\r\n]*',block)]
        else:
            lines=[s.partition('#')[0].split() for s in block.splitlines() if s.partition('#')[0].strip()]
        if not lines or len(lines[0])<3:
            raise ModelReadError('Incomplete node header')
        name=lines[0][2]
        attrs={}
        for i,(key,*args) in enumerate(lines):
            if key in ('verts','tverts','faces'):
                count=int(args[0])
                size={'verts':3,'tverts':2,'faces':7}[key]
                if count<0:
                    raise ModelReadError(f'{name} has a negative count for {key}')
                if not measure and count>len(lines)-i-1:
                    raise ModelReadError(f'{name} declares {count} {key} with {len(lines)-i-1} rows remaining')
                if count>L.VERTICES:
                    raise ModelLimit(f'{name} exceeds the mesh array limit')
                if key=='faces':
                    budget.consume(triangles=count)
                elif key=='verts':
                    budget.consume(vertices=count)
                if measure:
                    continue
                records=lines[i+1:i+1+count]
                if any(len(v)<size for v in records):
                    raise ModelReadError(f'{name} has an incomplete {key} record')
                try:
                    attrs[key]=np.array([v[:size] for v in records],int if key=='faces' else float)
                except (ValueError,OverflowError) as exc:
                    raise ModelReadError(f'{name} has an unreadable {key} record') from exc
            elif measure:
                continue
            elif key=='weights' and args:
                if not 0<=int(args[0])<=L.VERTICES:
                    raise ValueError('Invalid weight count')
                def arm(row,side):
                    return sum(float(w) for bone,w in zip(row[::2],row[1::2]) if bone in
                               (side+'bicep_g',side+'forearm_g',side+'hand_g',side+'shoulder_g'))
                attrs['arms']=np.array([[arm(row,'l'),arm(row,'r')] for row in lines[i+1:i+1+int(args[0])]])
            elif key in ('position','orientation','scale','diffuse'):
                attrs[key]=tuple(float(v) for v in args)
            elif key in ('parent','render','bitmap','materialname') and args:
                attrs[key]=args[0]
        attrs['kind']=lines[0][1]
        if features is not None:
            features.add(attrs['kind'])
        by_name.setdefault(name,[]).append(len(nodes))
        nodes.append((name,attrs))
    if not nodes:
        raise ModelReadError('No supported static MDL nodes found')
    if measure:
        return
    # Some shipped files reuse the parent's name for a child. Keep both
    # transforms and mesh records. A name alone is not a unique node ID.
    parents=[]
    for i,(key,a) in enumerate(nodes):
        parent=a.get('parent','null')
        if parent=='null':
            parents.append(None)
            continue
        candidates=by_name.get(parent,[])
        if not candidates:
            raise ModelReadError(f'{key} refers to missing parent {parent}')
        if len(candidates)>1:
            if candidates[0]>=i or candidates[1]<i:
                raise ModelReadError(f'Studio cannot distinguish multiple parents named {parent} for {key}')
        parents.append(candidates[0])
    placed={None:np.eye(4)}
    for index,(key,a) in enumerate(nodes):
        trail=[]
        seen=set()
        parent=index
        while parent not in placed:
            if parent in seen:
                raise ModelReadError(f'Circular parent link at {nodes[parent][0]}')
            seen.add(parent)
            trail.append(parent)
            parent=parents[parent]
        m=placed[parent]
        for child in reversed(trail):
            attrs=nodes[child][1]
            m=m@transform(attrs.get('position',(0,0,0)),attrs.get('orientation',(1,0,0,0)),attrs.get('scale',(1,))[0])
            placed[child]=m
        mesh=None
        if a['kind'] in ('trimesh','danglymesh','skin','animmesh') and a.get('render')!='0' and len(a.get('faces',[])):
            f=a['faces']
            nv=len(a.get('verts',[]))
            if not nv or f[:,:3].min()<0 or f[:,:3].max()>=nv:
                invalid=f[:,:3][(f[:,:3]<0)|(f[:,:3]>=nv)][0]
                raise ModelReadError(f'{key} refers to vertex {invalid} but has only {nv} vertices')
            nt=len(a.get('tverts',[]))
            if nt and (f[:,4:7].min()<0 or f[:,4:7].max()>=nt):
                raise ModelReadError(f'{key} has a face outside its {nt} texture coordinates')
            uv=a['tverts'][f[:,4:7]] if nt else np.zeros((len(f),3,2))
            mesh=Mesh(key,attach(a['verts'],m),f[:,:3],uv,a.get('bitmap','null'),a.get('materialname',''),a.get('diffuse',(1,1,1)))
            mesh.arms=a.get('arms')
        yield key,m,mesh


def parse(data,features=None,*,budget=None,measure=False,repeated=None):
    if len(data)>L.MODEL_BYTES:
        raise ModelLimit('Model exceeds the input size limit')
    if budget is None:
        budget=GeometryBudget()
    meshes=[]
    anchors={}
    reader=binary if data[:4]==bytes(4) else ascii_model
    try:
        for n,m,mesh in reader(data,features,budget,measure):
            if measure:
                continue
            if repeated is not None and n in anchors:
                repeated.add(n)
            anchors[n]=m
            if mesh is not None:
                if not np.isfinite(mesh.points).all() or not np.isfinite(mesh.uv).all():
                    raise ModelReadError(f'{n} contains a non-finite coordinate')
                meshes.append(mesh)
    except (ModelLimit,ModelReadError):
        raise
    except (ValueError,IndexError,KeyError,OverflowError,struct.error,TypeError) as exc:
        raise ModelReadError(str(exc) or 'Unsupported static MDL data') from exc
    return meshes,anchors


def weapon_effect_geometry(name,data):
    """Only classify narrowly supported cases outside the effect suffix table."""
    features=set()
    meshes,_=parse(data,features)
    if not meshes and 'emitter' in features and 'reference' not in features:
        return 'Emitter without a visible mesh'
    if name.endswith(('_mb','_blur')) and meshes and all(
            m.bitmap in ('blur_01','wessblur') for m in meshes):
        return 'Weapon motion blur'
    return None

"""Bake one county for the hero reel: height, normal, sun shadow, sky light, county and water masks, lines, buildings."""
import sys,json,glob,numpy as np,rasterio,math
from rasterio.warp import reproject,Resampling
from rasterio.transform import from_origin
from rasterio.features import rasterize
from rasterio.crs import CRS
from pyproj import Transformer
from scipy import ndimage as nd
from shapely.geometry import Polygon
import numba as nb
from pal import N,CDL
W='../../../worlds/'
CFG={'54047':(W+'54047_mcdowell_wv/',1.5,300,24),'16081':(W+'16081_teton_id/',1.7,250,20),'01131':(W+'01131_wilcox_al/',4.0,315,22)}
RES=20.
@nb.njit(parallel=True,fastmath=True)
def shadow(h,dx,dy,tan,res,n):
    H,Wd=h.shape;o=np.ones((H,Wd),np.float32)
    for i in nb.prange(H):
        for j in range(Wd):
            m=-1e9;d=1.
            while d<n:
                y=i+dy*d;x=j+dx*d
                if y<0 or x<0 or y>=H-1 or x>=Wd-1:break
                a=int(y);b=int(x);fy=y-a;fx=x-b
                v=(h[a,b]*(1-fx)+h[a,b+1]*fx)*(1-fy)+(h[a+1,b]*(1-fx)+h[a+1,b+1]*fx)*fy
                s=(v-h[i,j])/(d*res)-tan
                if s>m:m=s
                d+=1.+d*.02
            t=min(1.,max(0.,(.045-m)/.09));o[i,j]=t*t*(3-2*t)
    return o
@nb.njit(parallel=True,fastmath=True)
def sky(h,res,n):
    H,Wd=h.shape;o=np.zeros((H,Wd),np.float32);K=16
    for i in nb.prange(H):
        for j in range(Wd):
            acc=0.
            for k in range(K):
                an=2*math.pi*(k+.5)/K;dx=math.cos(an);dy=math.sin(an);m=0.;d=1.5
                while d<n:
                    a=int(i+dy*d+.5);b=int(j+dx*d+.5)
                    if a<0 or b<0 or a>=H or b>=Wd:break
                    s=(h[a,b]-h[i,j])/(d*res)
                    if s>m:m=s
                    d*=1.35
                acc+=1-m/math.sqrt(1+m*m)
            o[i,j]=acc/K
    return o
def main(f):
    d,ex,az,el=CFG[f];L=lambda n:json.load(open(d+'viewer_data/'+n+'.json'));tm=L('terrain_meta');crs=CRS.from_string(tm['utm'])
    ox,oy=Transformer.from_crs(4326,crs,always_xy=True).transform(*tm['enu_origin_deg'])
    B=np.array(L('boundaries')['county']);x0,y0=B.min(0)-1500;x1,y1=B.max(0)+1500
    w,h=int((x1-x0)/RES),int((y1-y0)/RES);T=from_origin(ox+x0,oy+y1,RES,RES)
    def warp(p,rs,dt,nod=np.nan):
        o=np.full((h,w),nod,dt)
        with rasterio.open(p) as r: reproject(rasterio.band(r,1),o,dst_transform=T,dst_crs=crs,resampling=rs,dst_nodata=nod)
        return o
    z=warp(glob.glob(d+'layers/terrain/*.tif')[0],Resampling.cubic,'f4');bad=~np.isfinite(z);print(f,(h,w),'holes',bad.mean())
    z=z[tuple(nd.distance_transform_edt(bad,return_distances=False,return_indices=True))]
    cd=warp(CDL,Resampling.nearest,'u1',0)
    loc=from_origin(x0,y1,RES,RES)
    wb=[Polygon(r['rings'][0],r['rings'][1:]) for r in L('waterbodies') if len(r['rings'][0])>3]
    g3=np.hypot(*np.mgrid[-3:4,-3:4])<=1.5;flat=nd.binary_dilation(nd.binary_opening((nd.maximum_filter(z,3)-nd.minimum_filter(z,3)<.02)&~bad,g3),g3);print('flat',flat.mean());wm=(nd.binary_opening(nd.gaussian_filter((cd==111).astype('f4'),1.)>.5,g3)|flat|(rasterize(wb,(h,w),transform=loc)>0 if wb else False));lab,n=nd.label(wm);sz=nd.sum(wm,lab,range(n+1));wm&=sz[lab]>90
    def sdf(m): return np.clip(nd.gaussian_filter(nd.distance_transform_edt(m)-nd.distance_transform_edt(~m),1.6)*RES,-400,400).astype('f4')
    ws=sdf(wm)
    # land cover as tone: woods darker, fields each their own shade
    t=np.zeros(256,'f4');t[1:80]=[.10+.32*((i*61)%17)/17 for i in range(1,80)];t[204:255]=[.10+.32*((i*61)%17)/17 for i in range(204,255)];t[[61,176,37,36]]=[.02,.12,.30,.38];t[121:125]=[.2,.3,.4,.5];t[[141,142,143,190,63]]=-.34;t[[152,64,195]]=-.08
    k=nd.median_filter(cd,5);tone=nd.gaussian_filter(t[k],.9)
    # land cover as the colour it has from the air in summer
    k=nd.median_filter(cd,3);lc=np.stack([nd.gaussian_filter(N[k][...,i],.8) for i in range(3)],-1)
    rng=np.random.default_rng(1);g=nd.gaussian_filter(rng.standard_normal((h,w)).astype('f4'),1.1);g2=nd.gaussian_filter(rng.standard_normal((h,w)).astype('f4'),9)
    wood=nd.gaussian_filter(np.isin(k,(141,142,143,190)).astype('f4'),.8)          # canopy grain: texture only, carries no data
    lc=lc*(1+wood*(np.clip(g/g.std(),-2,2)*.075+np.clip(g2/g2.std(),-2,2)*.05))[...,None]
    np.concatenate([lc,wood[...,None]],-1).astype('f4').tofile(f+'.c.f32')
    # county mask at 4x for a clean edge
    m=rasterize([Polygon(B)],(h,w),transform=loc)>0;cs=np.clip((nd.distance_transform_edt(m)-nd.distance_transform_edt(~m))*RES,-2000,2000).astype('f4')
    z0=float(z[m].min());ze=((z-z0)*ex).astype('f4');zs=nd.gaussian_filter(ze,.7)
    gy,gx=np.gradient(zs,RES);nl=np.sqrt(gx*gx+gy*gy+1)
    a=math.radians(az);sx,sy=math.sin(a),-math.cos(a);cut=np.where(m|(cs>-60),zs,0).astype('f4')
    sh=nd.gaussian_filter(shadow(cut,sx,sy,math.tan(math.radians(el)),RES,900),.8);ao=nd.gaussian_filter(sky(cut,RES,160),.8)
    np.stack([ze,ws,cs,ao],-1).astype('f4').tofile(f+'.a.f32');np.stack([-gx/nl,-gy/nl,sh,tone],-1).astype('f4').tofile(f+'.b.f32')
    def H(p):
        q=np.asarray(p,float);return nd.map_coordinates(ze,[(y1-q[:,1])/RES-.5,(q[:,0]-x0)/RES-.5],order=1,mode='nearest')
    def dens(p,s):
        p=np.asarray(p,float);o=[p[:1]]
        for a,b in zip(p[:-1],p[1:]):
            k=max(1,int(np.hypot(*(b-a))/s));o.append(a+(b-a)*np.arange(1,k+1)[:,None]/k)
        return np.concatenate(o)
    def inside(q): return nd.map_coordinates(cs,[(y1-q[:,1])/RES-.5,(q[:,0]-x0)/RES-.5],order=1,mode='constant',cval=-999)
    def lines(rs,s,up,wd,name):
        o=[]
        for r in rs:
            wid=wd(r)
            if not wid or len(r['pts'])<2:continue
            p=np.asarray(r['pts'],float)
            if s>=30 and len(p)>2:   # thin points closer than 12 m
                k=[0]
                for i in range(1,len(p)):
                    if np.hypot(*(p[i]-p[k[-1]]))>12 or i==len(p)-1:k.append(i)
                p=p[k]
            q=dens(p,s);ok=inside(q)>0;z_=H(q);z_=(np.maximum(z_,nd.gaussian_filter1d(nd.maximum_filter1d(z_,31),13,mode='nearest')) if name=='power' else z_)+up;i=np.arange(len(z_));t=np.clip(np.minimum(i,i[::-1])/7.,0,1);z_=(H(q)+up)*(1-t*t*(3-2*t))+z_*t*t*(3-2*t) if name=='power' else z_;l=np.r_[0,np.cumsum(np.hypot(*np.diff(q,axis=0).T))]
            v=np.c_[q[:,0],z_,-q[:,1],l]
            g=ok[:-1]&ok[1:];o.append(np.c_[v[:-1],v[1:],np.full(len(v)-1,wid)][g])
        o=np.concatenate(o).astype('f4') if o else np.zeros((0,9),'f4');o.tofile(f+'.'+name+'.f32');print(name,len(o))
    RW={'motorway':26,'trunk':24,'primary':22,'secondary':18,'tertiary':14,'unclassified':9,'residential':9,'motorway_link':14,'trunk_link':12,'service':5,'track':0}
    lines(L('roads'),40,3,lambda r:RW.get(r['hwy'],0),'roads')
    lines(L('power_lines'),50,45*min(ex,2),lambda r:12,'power')
    lines(L('hydrology'),40,2,lambda r:10 if r['name'] else 5,'hydro')
    lines([{'pts':B.tolist()}],30,4,lambda r:1,'rim0')
    q=dens(B,30);np.c_[q[:,0],H(q),-q[:,1]].astype('f4').tofile(f+'.rim.f32')
    b=[(x['c'][0],x['c'][1],x['w'],x['d'],x['h']) for x in L('buildings')];b=np.array(b);z_=H(b[:,:2]);k=inside(b[:,:2])>10
    np.c_[b[:,0],z_,-b[:,1],b[:,2:]][k].astype('f4').tofile(f+'.bld.f32')
    json.dump(dict(w=w,h=h,x0=x0,y1=y1,res=RES,ex=ex,top=float(ze[m].max()),sun=[sx*math.cos(math.radians(el)),math.sin(math.radians(el)),sy*math.cos(math.radians(el))],
      towns=[(t['name'],t['pos'][0],-t['pos'][1]) for t in L('places')['towns'] if t['in']]),open(f+'.json','w'));print(f,'top',ze[m].max())
main(sys.argv[1])

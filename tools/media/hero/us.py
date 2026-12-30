"""3,144 counties as Albers polygons in km, with Alaska and Hawaii in the usual insets."""
import shapefile,json,numpy as np
from pyproj import Transformer
from shapely.geometry import shape,Polygon
P={'48':'+proj=aea +lat_1=29.5 +lat_2=45.5 +lat_0=37.5 +lon_0=-96','AK':'+proj=aea +lat_1=55 +lat_2=65 +lat_0=50 +lon_0=-154','HI':'+proj=aea +lat_1=8 +lat_2=18 +lat_0=13 +lon_0=-157'}
T={k:Transformer.from_crs(4326,v+' +datum=NAD83',always_xy=True) for k,v in P.items()}
out=[];n=0
for r in shapefile.Reader('../dl/c/cb_2023_us_county_5m').iterShapeRecords():
    s=r.record['STATEFP']
    if int(s)>56:continue
    n+=1;k={'02':'AK','15':'HI'}.get(s,'48');g=shape(r.shape.__geo_interface__)
    have=len(out);big=None
    for p in getattr(g,'geoms',[g]):
        c=np.array(p.exterior.coords)
        if k=='AK':c[:,0]=np.where(c[:,0]>0,c[:,0]-360,c[:,0])
        x,y=T[k].transform(c[:,0],c[:,1]);x,y=np.array(x)/1e3,np.array(y)/1e3
        if k=='AK':x,y=x*.35-1850,y*.35-1560
        if k=='HI':x,y=x-1000,y-2150
        q=Polygon(np.c_[x,y]).buffer(-1.1 if k!='AK' else -.7,join_style=2).simplify(.35)
        f=Polygon(np.c_[x,y])
        if big is None or f.area>big.area:big=f
        for e in getattr(q,'geoms',[q]):
            if e.is_empty or e.area<25:continue
            out.append([r.record['GEOID'],[round(float(v),2) for v in np.array(e.exterior.coords)[:-1].ravel()]])
    if len(out)==have:   # too small for the gap: keep the county, drop the gap
        e=big.buffer(-.25,join_style=2);e=big if e.is_empty else max(getattr(e,'geoms',[e]),key=lambda a:a.area)
        out.append([r.record['GEOID'],[round(float(v),2) for v in np.array(e.exterior.coords)[:-1].ravel()]])
print(n,len({o[0] for o in out}),len(out),sum(len(o[1]) for o in out)//2);json.dump(out,open('us.json','w'))
for g in ['54047','16081','01131']:print(g,[np.array(o[1]).reshape(-1,2).mean(0) for o in out if o[0]==g])

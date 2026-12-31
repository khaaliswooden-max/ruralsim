"""Land cover shares of every county, as published with its map: shares.json {fips: {class: share}}."""
import json,urllib.request as U,concurrent.futures as F
H={'User-Agent':'Mozilla/5.0'};I=json.load(U.urlopen(U.Request('https://data.ruralsim.io/worlds/index.json',headers=H)));I=I.get('counties',I) if isinstance(I,dict) else I
DIR={c['dir'][:5]:c['dir'] for c in I};P={'54047','16081','01131','31173','20019'};ids=sorted(set(DIR)-P)
def f(i):
    for t in range(3):
        try:
            q=U.Request(f'https://data.ruralsim.io/worlds/{DIR[i]}/current/viewer_data/layer_meta.json',headers={'User-Agent':'Mozilla/5.0'})
            return i,json.load(U.urlopen(q,timeout=15)).get('land_cover',{}).get('shares')
        except Exception as e:x=str(e)
    return i,x
with F.ThreadPoolExecutor(24) as e:R=dict(e.map(f,ids))
import glob
for p in glob.glob('../../../worlds/*/viewer_data/layer_meta.json'):R[p.split('worlds/')[1][:5]]=json.load(open(p)).get('land_cover',{}).get('shares')
ok={k:v for k,v in R.items() if isinstance(v,dict)};json.dump(ok,open('shares.json','w'));bad=[(k,v) for k,v in R.items() if k not in ok];print(len(ok),len(bad),bad[:5])

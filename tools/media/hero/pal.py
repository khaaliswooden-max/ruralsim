"""Colour of each Cropland Data Layer class as it looks from the air in summer."""
import numpy as np
rgb=lambda s:[int(s[i:i+2],16)/255 for i in (0,2,4)]
N=np.tile(np.array(rgb('a3a062'),'f4'),(256,1))   # crops not named below
for c,s in {1:'7b8c44',5:'81964e',24:'c4ac69',23:'c4ac69',21:'c4b070',26:'b1a25d',36:'83985a',37:'a7a468',61:'b0997a',111:'44718f',112:'e8ecee',121:'919d77',122:'a8a695',123:'b2ada1',124:'bbb5aa',
    131:'b39e80',141:'56713f',142:'3a5a3d',143:'486640',152:'98996a',176:'98a662',190:'5a7350',195:'7f9160'}.items():N[c]=rgb(s)
CDL='/vsicurl/https://data.ruralsim.io/cdl/2025_30m_cdls_cog.tif'

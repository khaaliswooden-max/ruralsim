"""The stills shown before the reel plays: its first frame, wide and cropped for phones."""
import subprocess,sys
from PIL import Image
subprocess.run(['ffmpeg','-v','error','-y','-i','out/c00.mp4','-frames:v','1','-vf','scale=in_color_matrix=bt709','-pix_fmt','rgb24','-update','1','out/frame0.png'],check=True)
i=Image.open('out/frame0.png').convert('RGB');o=sys.argv[1]
i.resize((2560,1440),Image.LANCZOS).save(o+'/hero.jpg',quality=74,optimize=True,progressive=True)
i.crop((960,0,2688,2160)).resize((1080,1350),Image.LANCZOS).save(o+'/hero-phone.jpg',quality=70,optimize=True,progressive=True)

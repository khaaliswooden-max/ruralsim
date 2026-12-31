"""The stills shown before the reel plays: the first frame of the wide cut and of the phone cut."""
import subprocess,sys
from PIL import Image
o=sys.argv[1]
for k,name,size,q in (('wide','hero.jpg',(2560,1440),74),('tall','hero-phone.jpg',(1080,2160),70)):
    subprocess.run(['ffmpeg','-v','error','-y','-i',f'out/{k}00.mp4','-frames:v','1','-vf','scale=in_color_matrix=bt709','-pix_fmt','rgb24','-update','1',f'out/{k}0.png'],check=True)
    Image.open(f'out/{k}0.png').convert('RGB').resize(size,Image.LANCZOS).save(f'{o}/{name}',quality=q,optimize=True,progressive=True)

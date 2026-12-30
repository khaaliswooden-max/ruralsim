# The homepage reel (D-229)

Draws `site/media/hero-*.mp4` from the pilot counties in `worlds/`, one frame at a time, at 3840 by 2160.

1. `pip install numpy scipy rasterio pyproj shapely numba pillow pyshp`, then `python prep.py 54047` (and `16081`, `01131`): height, sun shadow, sky light, water, lines and buildings for each county.
2. Unzip the Census `cb_2023_us_county_5m` shapefile into `../dl/c/`, then `python us.py`: the 3,144 county blocks.
3. Copy `site/vendor/three-r160/three.module.js` here, `mkdir out`, then `bash all.sh`: twelve 60-frame parts in `out/`, two at a time (about 9 GB of memory).
4. `bash encode.sh`: joins the parts and writes every size and both stills.

`reel.js` holds the look, camera paths and cut times. If a cut moves, change `CUES` in `site/hero.js` too.

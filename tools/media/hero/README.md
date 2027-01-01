# The county reel (D-229, look changed by D-230)

Since D-232 the homepage film is `tools/media/opening/build.sh`, which takes its last 14 seconds from this reel. Run `encode.sh` with another output folder, or it overwrites the film.

Draws `site/media/hero-*.mp4` from the pilot counties in `worlds/`, one frame at a time: 3840 by 2160 for wide screens, and a separate 1080 by 2160 cut, with its own camera, for phones.

1. `pip install numpy scipy rasterio pyproj shapely numba pillow pyshp`, then `python prep.py 54047` (and `16081`, `01131`): height, sun shadow, sky light, land cover, water, lines and buildings for each county. Land cover is read from the 2025 Cropland Data Layer; `pal.py` holds the colour of each class.
2. Unzip the Census `cb_2023_us_county_5m` shapefile into `../dl/c/`. Run `python shares.py` (each county's published land cover shares), then `python us.py`: the 3,144 county blocks and their colours.
3. Copy `site/vendor/three-r160/three.module.js` here, then `bash all.sh wide` and `bash all.sh tall`: twelve 60-frame parts each in `out/`, two at a time (about 9 GB of memory).
4. `bash encode.sh`: joins the parts and writes every size and both stills.

`node fr.js` draws single test frames. `reel.js` holds the look, camera paths and cut times. If a cut moves, change the start times in `tools/media/opening/build.sh` too.

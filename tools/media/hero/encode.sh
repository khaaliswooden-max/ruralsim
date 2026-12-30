#!/bin/bash
# Join the rendered parts and write the web files. AV1 is 10-bit, so the blue sky does not band; H.264 is the fallback.
set -e
cd "$(dirname "$0")"; M=${1:-../../../site/media}
for f in out/c??.mp4; do echo "file '$PWD/$f'"; done > out/list.txt
IN="-v error -y -f concat -safe 0 -i out/list.txt"; C="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart -an"
PH="crop=1728:2160:960:0,scale=1080:1350:flags=lanczos"; HD="scale=1920:1080:flags=lanczos"
av1(){ ffmpeg $IN -vf "$1,format=yuv420p10le" -c:v libsvtav1 -preset 7 -crf $2 -g 120 -svtav1-params tune=0 $C "$M/hero-$3.av1.mp4"; }
avc(){ ffmpeg $IN -vf "$1,format=yuv420p" -c:v libx264 -preset slow -crf $2 -profile:v high -g 60 $C "$M/hero-$3.mp4"; }
av1 null 46 2160; avc null 28 2160
av1 "$HD" 46 1080; avc "$HD" 28 1080
av1 "$PH" 50 phone; avc "$PH" 31 phone
python3 stills.py "$M"

#!/bin/bash
# Join the rendered parts and write the web files. AV1 is 10-bit, so the paper sky does not band; H.264 is the fallback.
set -e
cd "$(dirname "$0")"; M=${1:-../../../site/media}
for k in wide tall; do for f in out/$k??.mp4; do echo "file '$PWD/$f'"; done > out/$k.txt; done
C="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart -an"
src(){ [ $1 = phone ] && k=tall || k=wide; IN="-v error -y -f concat -safe 0 -i out/$k.txt"; }
av1(){ src $3; ffmpeg $IN -vf "$1,format=yuv420p10le" -c:v libsvtav1 -preset 7 -crf $2 -g 120 -svtav1-params tune=0 $C "$M/hero-$3.av1.mp4"; }
avc(){ src $3; ffmpeg $IN -vf "$1,format=yuv420p" -c:v libx264 -preset slow -crf $2 -profile:v high -g 60 $C "$M/hero-$3.mp4"; }
HD="scale=1920:1080:flags=lanczos"
av1 null 40 2160; avc null 25 2160
av1 "$HD" 40 1080; avc "$HD" 25 1080
av1 null 44 phone; avc null 28 phone
python3 stills.py "$M"

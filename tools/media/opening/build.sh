#!/bin/bash
# The homepage film (D-232): public footage of people at work and two photographs of a rural hospital, 13.2 s,
# then the county reel of D-230 cut to 14 s. If the people section changes length, change MAPS in site/hero.js.
#   bash build.sh CLIPS REEL_4K REEL_PHONE [OUT]
# CLIPS holds <dvidshub id>.mp4, each downloaded from https://www.dvidshub.net/video/<id>, and two USDA Rural
# Development photographs of a parish hospital in Louisiana, June 2019, in the 3840-pixel version from Wikimedia Commons:
# "West Feliciana Parish Hospital June 2019 - 3.jpg", passed through clear_sign.py, as front.jpg, and
# "20190625-RD-PJK-1721 TONED.jpg" as er.jpg. Other shots in that set have people facing the camera: check before swapping.
# REEL_4K and REEL_PHONE are the wide and phone reels that tools/media/hero draws.
set -e
IN=$1; R=$2; RP=$3; cd "$(dirname "$0")"; M=${4:-$PWD/../../../site/media}; mkdir -p out
X="-c:v libx264 -preset veryfast -crf 12 -pix_fmt yuv420p -r 30 -an"
# Each shot is cut so nobody's face can be made out. Watch every frame at full size before changing a start time.
# The first is darkened to a silhouette. Every source frame is used once, so nothing is blended or enlarged.
SIL="curves=all='0/0 0.22/0.015 0.38/0.10 0.55/0.45 0.75/0.76 1/1',eq=saturation=0.85,"
cut(){ # n id start frames wide-crop phone-x(in the wide frame) grade
  ffmpeg -v error -y -ss $3 -i "$IN/$2.mp4" -filter_complex "[0]$5$7setpts=N/30/TB,setsar=1,format=yuv420p,split[w][p];[p]crop=1080:2160:$6:0[q]" \
    -map '[w]' -frames:v $4 $X out/wide$1.mp4 -map '[q]' -frames:v $4 $X out/phone$1.mp4; }
cut 1 1013048 0     54 "crop=3840:2160:1000:0," 710 "$SIL" & cut 2 1024804 77.3 48 "" 1960 "" & wait   # sawyer; rider
cut 3 1009141 39.2  48 "" 1070 "" & cut 4 1027970 14.6 48 "" 1110 "" & wait                            # phone; trencher
cut 5 1024804 129.3 48 "" 880 "" & cut 6 1029795 9.3 54 "" 1260 "eq=gamma=1.15," & wait                # herd; orchard
# a slow move across a still: start x y w, end x y w, in the photograph's own pixels
still(){ # out photo frames WxH x y w x y w
  local W=${4%x*} H=${4#*x} n="on/$3"; local X0="($5+($8-$5)*$n)" Y0="($6+($9-$6)*$n)" w="($7+(${10}-$7)*$n)"; local h="($w*$H/$W)"
  ffmpeg -v error -y -loop 1 -framerate 30 -i "$IN/$2.jpg" -vf "format=yuv444p,perspective=x0='$X0':y0='$Y0':x1='$X0+$w':y1='$Y0':x2='$X0':y2='$Y0+$h':x3='$X0+$w':y3='$Y0+$h':interpolation=cubic:eval=frame,scale=$4:flags=lanczos,setsar=1,format=yuv420p" -frames:v $3 $X out/$1.mp4; }
still widefront front 48 3840x2160 0 120 3840 60 90 3700 & still phonefront front 48 1080x2160 1530 150 1180 1590 200 1080 & wait
still wideer er 48 3840x2160 0 180 3840 100 280 3700 & still phoneer er 48 1080x2160 2080 10 1270 2150 80 1190 & wait
land(){ ffmpeg -v error -y -ss 0.5 -t 4 -i "$1" -ss 6 -t 4 -i "$1" -ss 12.2 -t 4 -i "$1" -ss 19.4 -t 3.6 -i "$1" -filter_complex \
  "[0]fps=30,settb=1/30[a];[1]fps=30,settb=1/30[b];[2]fps=30,settb=1/30[c];[3]fps=30,settb=1/30[d];[a][b]xfade=duration=0.5:offset=3.5[x];[x][c]xfade=duration=0.5:offset=7[y];[y][d]xfade=duration=0.5:offset=10.5,setsar=1,format=yuv420p" \
  -frames:v 420 $X out/${2}7.mp4; }
land "$R" wide & land "$RP" phone & wait
for k in wide phone; do for i in 1 2 3 4 front er 5 6 7; do echo "file '$PWD/out/$k$i.mp4'"; done > out/$k.txt
  ffmpeg -v error -y -f concat -safe 0 -i out/$k.txt -c copy -movflags +faststart out/$k.mp4; done
C="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart -an"
av1(){ ffmpeg -v error -y -i out/$1.mp4 -vf "$2,format=yuv420p10le" -c:v libsvtav1 -preset 8 -crf $3 -g 120 -svtav1-params tune=0 $C "$M/hero-$4.av1.mp4"; }
avc(){ ffmpeg -v error -y -i out/$1.mp4 -vf "$2,format=yuv420p" -c:v libx264 -preset medium -crf $3 -maxrate $5 -bufsize 16M -profile:v high -g 60 $C "$M/hero-$4.mp4"; }
HD="scale=1920:1080:flags=lanczos"
av1 wide null 46 2160; avc wide null 27 2160 12M
av1 wide "$HD" 42 1080 & avc wide "$HD" 26 1080 6M & wait
av1 phone null 46 phone & avc phone null 28 phone 5M & wait
ffmpeg -v error -y -i out/wide.mp4 -vf scale=2560:1440:flags=lanczos -frames:v 1 -q:v 7 "$M/hero.jpg"     # frame 0, so the film starts where the still was
ffmpeg -v error -y -i out/phone.mp4 -frames:v 1 -q:v 7 "$M/hero-phone.jpg"

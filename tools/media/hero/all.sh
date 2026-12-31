#!/bin/bash
# bash all.sh wide|tall : twelve 60-frame parts, two at a time
k=${1:-wide}; [ $k = tall ] && S="1080 2160" || S="3840 2160"; export k S; mkdir -p out
one(){ i=$1; o=out/$k$i.mp4; [ -f $o ] && return; for t in 1 2 3 4 5; do node render.js $S $((10#$i*60)) $((10#$i*60+60)) 30 out/t$k$i.mp4 > out/r$k$i.log 2>&1 && grep -q done out/r$k$i.log && mv out/t$k$i.mp4 $o && return; done; echo FAIL $i; }
export -f one; printf "%02d\n" $(seq 0 11) | xargs -P 2 -I{} bash -c 'one {}'

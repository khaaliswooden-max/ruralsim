one(){ i=$1; [ -f out/c$i.mp4 ] && return; for t in 1 2 3 4 5; do node render.js 3840 2160 $((10#$i*60)) $((10#$i*60+60)) 30 out/t$i.mp4 > out/r$i.log 2>&1 && grep -q done out/r$i.log && mv out/t$i.mp4 out/c$i.mp4 && return; done; echo FAIL $i; }
export -f one; printf "%02d\n" $(seq 0 11) | xargs -P 2 -I{} bash -c 'one {}'

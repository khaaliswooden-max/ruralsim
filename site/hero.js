// The opening reel. It sends the lightest file that still looks sharp on this screen, and sends nothing until asked
// when the reader prefers less motion, is saving data, or is on a slow connection.
const $ = id => document.getElementById(id), hero = $('hero'), v = $('reel'), btn = $('reelbtn');

// seconds into the loop, then what the picture shows (cuts are set in tools/media/hero/reel.js)
const CUES = [[0, 'United States', 'Every county, one block each'], [5.85, 'McDowell County, West Virginia', 'Ridges, roads and power lines'],
  [11.85, 'Teton County, Idaho', 'The valley around Driggs'], [17.65, 'Wilcox County, Alabama', 'The Alabama River'], [23.65, 'United States', 'Every county, one block each']];

export function pickReel({ width, dpr = 1, av1 = false, net = {} }) {
  const px = width * Math.min(dpr, 3), down = net.downlink ?? 10;   // downlink in Mbps, capped at 10 by browsers
  const size = width <= 720 ? 'phone' : px > 2000 && down >= 8 ? '2160' : '1080';
  return `/media/hero-${size}${av1 ? '.av1' : ''}.mp4`;
}
export const holdBack = ({ reduce, net = {} }) => !!(reduce || net.saveData || /2g|3g/.test(net.effectiveType || ''));

if (hero) {
  const net = navigator.connection || {}, reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const av1 = v.canPlayType('video/mp4; codecs="av01.0.13M.10"') === 'probably';
  let wanted = !holdBack({ reduce: reduce.matches, net });
  const cue = () => { const c = CUES.findLast(q => v.currentTime >= q[0]) || CUES[0]; if ($('place').textContent !== c[1]) { $('place').textContent = c[1]; $('shows').textContent = c[2]; } };
  const show = () => { hero.classList.toggle('play', wanted); btn.setAttribute('aria-label', `${wanted ? 'Pause' : 'Play'} the background video`); };
  const start = () => {
    if (!v.getAttribute('src')) v.src = pickReel({ width: innerWidth, dpr: devicePixelRatio, av1, net });
    v.play().catch(e => { if (e.name === 'NotAllowedError') { wanted = false; show(); } });   // low-power mode: leave the still and the button
  };
  // a file this browser can't decode falls back once to H.264
  v.addEventListener('error', () => { if (v.src.includes('.av1')) { v.src = v.src.replace('.av1', ''); if (wanted) start(); } });
  v.addEventListener('playing', () => hero.classList.add('on'));
  v.addEventListener('timeupdate', cue);
  btn.addEventListener('click', () => { wanted = !wanted; show(); wanted ? start() : v.pause(); });
  reduce.addEventListener('change', () => { if (reduce.matches) { wanted = false; show(); v.pause(); } });
  // plays only while on screen
  new IntersectionObserver(([e]) => { if (!wanted) return; e.isIntersecting ? start() : v.pause(); }, { threshold: .05 }).observe(hero);
  cue(); show(); $('cue').hidden = false;
  $('find').addEventListener('click', e => { const box = document.querySelector('.jump input'); if (box) { e.preventDefault(); box.focus(); } });
}

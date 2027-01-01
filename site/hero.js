// The opening reel. It sends the lightest file that still looks sharp on this screen, and sends nothing until asked
// when the reader prefers less motion, is saving data, or is on a slow connection.
const $ = id => document.getElementById(id), hero = $('hero'), v = $('reel'), btn = $('reelbtn');

// seconds into the loop, then what the county map shows (cuts are set in tools/media/opening/build.sh). The people and
// places before the first map carry no caption.
const MAPS = [[13.2, 'McDowell County, West Virginia', 'Forested ridges around Welch'], [16.95, 'Teton County, Idaho', 'The valley around Driggs'],
  [20.45, 'Wilcox County, Alabama', 'The Alabama River'], [23.95, 'United States', 'County blocks, colored by land cover']];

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
  let past = false;   // the hero has scrolled up behind the header
  const tone = () => {
    const m = MAPS.findLast(q => v.currentTime >= q[0]);
    document.documentElement.classList.toggle('land', past || !!m);
    $('cue').hidden = !m;
    if (m && $('place').textContent !== m[1]) { $('place').textContent = m[1]; $('shows').textContent = m[2]; }
  };
  const show = () => { hero.classList.toggle('play', wanted); btn.setAttribute('aria-label', `${wanted ? 'Pause' : 'Play'} the background video`); };
  const start = () => {
    if (!v.getAttribute('src')) v.src = pickReel({ width: innerWidth, dpr: devicePixelRatio, av1, net });
    v.play().catch(e => { if (e.name === 'NotAllowedError') { wanted = false; show(); } });   // low-power mode: leave the still and the button
  };
  // a file this browser can't decode falls back once to H.264
  v.addEventListener('error', () => { if (v.src.includes('.av1')) { v.src = v.src.replace('.av1', ''); if (wanted) start(); } });
  v.addEventListener('playing', () => hero.classList.add('on'));
  v.addEventListener('timeupdate', tone);
  btn.addEventListener('click', () => { wanted = !wanted; show(); wanted ? start() : v.pause(); });
  reduce.addEventListener('change', () => { if (reduce.matches) { wanted = false; show(); v.pause(); } });
  // plays only while on screen
  new IntersectionObserver(([e]) => { if (!wanted) return; e.isIntersecting ? start() : v.pause(); }, { threshold: .05 }).observe(hero);
  // over pale maps and the footer the header turns from dark glass to paper
  new IntersectionObserver(([e]) => { past = !e.isIntersecting; tone(); }, { rootMargin: '-74px 0px 0px' }).observe(hero);
  tone(); show(); btn.hidden = false;
}

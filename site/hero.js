// The opening reel. It sends the lightest file that still looks sharp on this screen, and sends nothing until asked
// when the reader prefers less motion, is saving data, or is on a slow connection.
const $ = id => document.getElementById(id), hero = $('hero'), v = $('reel'), btn = $('reelbtn');

// seconds into the loop, then what the picture shows (cuts are set in tools/media/opening/build.sh)
const LAND = 10;   // people before this second, county maps after it
const CUES = [[0, 'Forest crew', 'Clears timber after a wildfire'], [1.8, 'Rancher', 'Brings the herd in on horseback'], [3.4, 'Farmer', 'Runs irrigation from a phone'],
  [5, 'Pipeline crew', 'Trenches a water line for livestock'], [6.6, 'Ranch hands', 'Move cattle at the end of the season'], [8.2, 'Family farm', 'Two generations walk their orchard'],
  [LAND, 'McDowell County, West Virginia', 'Forested ridges around Welch'], [13.75, 'Teton County, Idaho', 'The valley around Driggs'],
  [17.25, 'Wilcox County, Alabama', 'The Alabama River'], [20.75, 'United States', 'County blocks, colored by land cover']];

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
  const cue = () => { document.documentElement.classList.toggle('land', past || v.currentTime >= LAND); const c = CUES.findLast(q => v.currentTime >= q[0]) || CUES[0]; if ($('place').textContent !== c[1]) { $('place').textContent = c[1]; $('shows').textContent = c[2]; } };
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
  // over pale maps and the footer the header turns from dark glass to paper
  new IntersectionObserver(([e]) => { past = !e.isIntersecting; cue(); }, { rootMargin: '-74px 0px 0px' }).observe(hero);
  cue(); show(); $('cue').hidden = false;
}

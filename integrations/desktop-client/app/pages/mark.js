// The name of the person and the time, faintly over the outside websites: the same tile as the Desk's own (nameTile in
// www/place_holder.html), so both look alike. The app says the line. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, el = document.getElementById('mark');
  if (!wc) return;
/* NAME-ON-SCREEN-BEGIN: the same text as in www/place_holder.html (tests/unit/mark.test.js) */
/* One tile, twice the text, repeated without a seam; so far apart that a long name never meets its neighbour (owner, 28 December 2026). Dark letters with a light edge: they show on light and on dark. */
function nameSize(width,two){return[Math.ceil(width)+260,Math.max(360,Math.ceil(width*.342)+170)+(two?20:0)];}
/* A narrow window: one whole name is always to be read (28 December 2026). one: the width of the whole line,
   half: of the wider of its two halves (the name; the date and time), at 16 pixels; W, H: the window. Where a whole name stands in the window
   already, nothing changes. Else the picture is shifted so that a name stands in the middle; does the line not fit so, it stands in two
   lines; do these not fit, they get smaller. */
function nameFit(one,half,W,H){const box=(l,two,k)=>{const t=(two?20:14)*k;return[l*.47+t*.342,l*.171+t*.94];},
 put=(width,two,scale)=>{const[w,h]=nameSize(width,two),[a,b]=box(width,two,scale),sees=(at,step,r,size)=>{for(let x=at;x<=size-r;x+=step)if(x>=r)return true;return false;};
  if([1,3].some(q=>sees(w*q/4,w,a,W)&&sees(h*q/4,h,b,H)))return{two,scale,width,x:0,y:0};return 2*a<=W&&2*b<=H?{two,scale,width,x:Math.round(W/2-w/4),y:Math.round(H/2-h/4)}:null;};
 const[a,b]=box(half,true,1),k=Math.max(.3,Math.min(1,W/(2*a),H/(2*b))*.98);
 return put(one,false,1)||put(half,true,1)||put(half*k,true,k)||{two:true,scale:k,width:half*k,x:0,y:0};}
const nameHalves=text=>text.replace(/ · (?=\d+ \w{3} \d+ · \d\d:\d\d$)/,'\n');
/* text: one line, or two with a line break between them */
function nameTile(text,strength,width,scale=1){const two=text.includes('\n'),[w,h]=nameSize(width,two),px=n=>Math.round(n*scale*100)/100,safe=text.replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';').split('\n').map(s=>s.replace(/\p{Cc}/gu,' '));let out='';
 for(const x of[-w,0,w])for(const y of[-h,0,h])for(const[a,b]of[[w/4,h/4],[w*3/4,h*3/4]]){const X=x+a,Y=y+b,turn=' transform="rotate(-20 '+X+' '+Y+')">';out+=two?'<g'+turn+'<text x="'+X+'" y="'+(Y-px(5))+'">'+safe[0]+'</text><text x="'+X+'" y="'+(Y+px(15))+'">'+safe[1]+'</text></g>':'<text x="'+X+'" y="'+Y+'"'+turn+safe[0]+'</text>';}
 return'<svg xmlns="http://www.w3.org/2000/svg" width="'+w+'" height="'+h+'"><g opacity="'+({1:.07,2:.13,3:.22}[strength]||.07)+'" font-family="system-ui,sans-serif" font-size="'+px(16)+'" font-weight="600" text-anchor="middle" fill="#000" stroke="#fff" stroke-width="'+px(2.5)+'" stroke-linejoin="round" paint-order="stroke">'+out+'</g></svg>';}
/* NAME-ON-SCREEN-END */
  const pen = document.createElement('canvas').getContext('2d');
  let last = '', now = null, layer = el;
  async function show(state) {
    const {name = '', strength = 1} = state || {};
    now = state;
    pen.font = '600 16px system-ui,sans-serif';
    const long = (t) => pen.measureText(t).width, both = nameHalves(name), fit = nameFit(long(name), Math.max(...both.split('\n').map(long)), innerWidth, innerHeight);
    const mine = name && name + strength + JSON.stringify(fit);
    if (mine === last) return;      // the same picture: it stays as it is
    last = mine;
    if (!name) { layer.style.backgroundImage = ''; return; }
    const img = new Image();
    img.src = 'data:image/svg+xml,' + encodeURIComponent(nameTile(fit.two ? both : name, strength, fit.width, fit.scale));
    try { await img.decode(); } catch { if (mine === last) last = null; return; }      // the one before stays; without one the websites stay covered
    if (mine !== last) return;
    // The new picture is on the screen before the old one goes: there is no moment without a name.
    const old = layer.style.backgroundImage ? layer : null;
    if (old) { layer = document.createElement('div'); layer.id = 'mark'; layer.setAttribute('aria-hidden', 'true'); }
    layer.style.backgroundImage = `url("${img.src}")`;
    layer.style.backgroundPosition = `${fit.x}px ${fit.y}px`;
    if (old) { old.before(layer); requestAnimationFrame(() => requestAnimationFrame(() => old.remove())); }
    wc.act('drawn');
  }
  // Another size of the window: only when the picture is another one then.
  addEventListener('resize', () => { if (now) show(now); });
  wc.on('state', show);
  Promise.resolve(wc.state()).then(show);
})();

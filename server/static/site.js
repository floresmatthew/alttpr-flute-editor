/* Small touches shared by every page. The pages work without it.
   - Light/Dark button (the choice is saved in this browser; theme.js applies it before the page draws)
   - closes the Help menu on an outside click or Esc
   - [data-play="<hex>"] buttons play a tune, then pause and resume it; [data-copy="<text>"] buttons copy text
   - FluteStars: the rating block (stars plus average); rates through the API without a reload */
(function(){
var root=document.documentElement, $=function(id){return document.getElementById(id)};

function effectiveTheme(){
  var t=root.getAttribute('data-theme');if(t)return t;
  return window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
}
var SUN='<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="3.2" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.4 1.4M11.6 11.6L13 13M3 13l1.4-1.4M11.6 4.4L13 3" stroke="currentColor" stroke-width="1.5"/></svg>';
var MOON='<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M13.5 10.2A6 6 0 0 1 5.8 2.5a6 6 0 1 0 7.7 7.7z" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
function paintTheme(){
  var b=$('themeBtn');if(!b)return;
  var dark=effectiveTheme()==='dark';
  b.innerHTML=(dark?SUN:MOON)+'<span>'+(dark?'Light':'Dark')+'</span>';
  b.setAttribute('aria-label',dark?'Switch to light mode':'Switch to dark mode');
}
var tb=$('themeBtn');
if(tb){
  tb.hidden=false;
  tb.onclick=function(){
    var t=effectiveTheme()==='dark'?'light':'dark';
    root.setAttribute('data-theme',t);
    try{localStorage.setItem('flute-theme',t)}catch(e){}
    paintTheme();
  };
  if(window.matchMedia){var mq=matchMedia('(prefers-color-scheme: dark)');if(mq.addEventListener)mq.addEventListener('change',paintTheme)}
  paintTheme();
}

var help=document.querySelector('.nav details');
if(help){
  document.addEventListener('click',function(e){if(help.open&&!help.contains(e.target))help.open=false});
  help.addEventListener('keydown',function(e){if(e.key==='Escape'){help.open=false;help.querySelector('summary').focus()}});
}

/* Play/pause. One tune plays at a time: starting another (or the editor's Play) stops this one. */
var PLAY='<path d="M3 1.5v9l7-4.5z"/>',PAUSE='<path d="M2.5 1.5h2.5v9H2.5zM7 1.5h2.5v9H7z"/>',current=null;
function paint(b,state){ /* state: idle, playing, paused */
  var svg=b.querySelector('svg'),name=b.getAttribute('data-title')||'tune';
  if(svg)svg.innerHTML=state==='playing'?PAUSE:PLAY;
  b.setAttribute('aria-pressed',state==='idle'?'false':'true');
  b.setAttribute('aria-label',(state==='playing'?'Pause ':state==='paused'?'Resume ':'Play ')+name);
}
function toggle(b){
  var C=window.FluteCore;if(!C)return;
  if(b===current&&C.playing()){
    if(C.paused()){C.resume();paint(b,'playing')}else{C.pause();paint(b,'paused')}
    return;
  }
  try{
    C.playHex(b.getAttribute('data-play'),function(k){if(k===-1&&current===b){current=null;paint(b,'idle')}});
    if(C.playing()){current=b;paint(b,'playing')}
  }catch(err){}
}

document.addEventListener('click',function(e){
  var p=e.target.closest&&e.target.closest('[data-play]');
  if(p){toggle(p);return}
  var c=e.target.closest&&e.target.closest('[data-copy]');
  if(c){
    var t=c.getAttribute('data-copy'),label=c.textContent;
    var done=function(msg){c.textContent=msg;setTimeout(function(){c.textContent=label},1500)};
    try{navigator.clipboard.writeText(t).then(function(){done('Copied')},function(){done('Copy blocked')})}catch(err){done('Copy blocked')}
  }
});
/* ---- ratings ----
   Same markup as the stars macro in _ui.html. t is a tune from the API; t.rate says whether this
   person may rate it ("yes") or why not. */
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function buildStars(t){
  var wrap=el('div','rating'),mine=t.my_rating||0,avg=Math.round((t.rating||0)*4)/4,can=t.rate==='yes';
  wrap.setAttribute('data-track',t.id);
  var box=el('span','stars'+(can&&mine?' mine':''));
  if(can){box.setAttribute('role','group');box.setAttribute('aria-label','Your rating for '+t.title)}
  else{box.setAttribute('role','img');box.setAttribute('aria-label',t.ratings?'Rated '+avg+' out of 5':'Not rated yet')}
  for(var n=5;n>=1;n--){
    var f=can&&mine?(mine>=n?1:0):Math.max(0,Math.min(1,avg-n+1)),s=el(can?'button':'span');
    if(can){s.type='button';s.name='score';s.value=n;s.title='Rate '+n;
      s.setAttribute('aria-label','Rate '+n+(n===1?' star':' stars'));s.setAttribute('aria-pressed',mine===n?'true':'false')}
    s.style.setProperty('--f',Math.round(f*100)+'%');s.appendChild(el('span',null,'★'));box.appendChild(s);
  }
  wrap.appendChild(box);
  var note=el('span','small muted note');
  if(t.ratings){var a=el('span',null,t.rating.toFixed(1)+' ('+t.ratings+')');a.title='Average of '+t.ratings+(t.ratings===1?' rating':' ratings');note.appendChild(a)}
  else note.textContent='No ratings';
  if(t.rate==='own')note.appendChild(document.createTextNode(' · your tune'));
  if(t.rate==='signin'){note.appendChild(document.createTextNode(' · '));var l=el('a',null,'sign in to rate');l.href='/auth/login';note.appendChild(l)}
  wrap.appendChild(note);
  if(can&&mine){var c=el('button','linkbtn small clear','Clear');c.type='button';c.name='score';c.value='clear';wrap.appendChild(c)}
  return wrap;
}
function rate(btn){
  var wrap=btn.closest('.rating'),id=wrap.getAttribute('data-track'),v=btn.value,clear=v==='clear';
  wrap.classList.add('busy');
  fetch('/api/tracks/'+id+'/rating',{method:clear?'DELETE':'PUT',credentials:'same-origin',
    headers:{'X-Requested-With':'fetch','Content-Type':'application/json'},body:clear?null:JSON.stringify({score:+v})})
  .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Rating failed.');return j})})
  .then(function(t){
    var fresh=buildStars(t);wrap.replaceWith(fresh);
    var f=fresh.querySelector(clear?'button[name=score]':'button[value="'+v+'"]');if(f)f.focus();
    document.dispatchEvent(new CustomEvent('flute:rated',{detail:t}));
  },function(err){
    wrap.classList.remove('busy');
    var n=wrap.querySelector('.note');if(n){n.textContent=err.message;n.classList.add('bad')}
  });
}
window.FluteStars={build:buildStars};
document.addEventListener('click',function(e){
  var b=e.target.closest&&e.target.closest('.rating button[name=score]');
  if(!b)return;
  e.preventDefault();rate(b);
});

/* Buttons that need JavaScript are hidden until it runs. */
Array.prototype.forEach.call(document.querySelectorAll('[data-needs-js]'),function(el){el.hidden=false});
})();

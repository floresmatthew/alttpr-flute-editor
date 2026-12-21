/* The staff editor on the home page. Byte format and audio live in core.js.
   It holds two tunes, one per part: the travel tune (played when you fly) and the optional
   weathervane tune (the flute activation song, played once, when the flute is first used at the weathervane). The
   switch above the staff picks which one the staff, the note controls and the hex box show. */
(function(){
var C=window.FluteCore, BASE=0xAB;
var ORIGINALS={
  travel:"E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00",
  activation:"E0 0D 0E 3C AB B0 B2 B7 B2 66 B4 0E AB B0 B2 B7 B2 66 B4 0E AD B2 B4 B9 B4 66 B5 0E B4 B5 B7 78 B2 0E B0 B5 B9 BE BB 66 BC 0E BC BB B9 B7 B9 66 B4 0E AB B2 B4 B7 B2 66 B5 0E B5 B2 AF 78 B0 00"};
var WRITES={travel:'Writes at 0xD1750 (SNES $1A9750)',activation:'Writes at 0xD0FD4 (SNES $1A8FD4), and its echo at 0xD0F93'};
var BUDGETS={travel:C.BUDGET,activation:C.ACT_BUDGET};
/* How long a list of notes plays, in seconds. The game's own tunes are the length to aim for. */
function secsOf(ns){return ns.reduce(function(a,n){return a+n.dur},0)*C.msTick()/1000}
var GAME_SECS={travel:secsOf(C.parseHex(ORIGINALS.travel)),activation:secsOf(C.parseHex(ORIGINALS.activation))};
Array.prototype.forEach.call(document.querySelectorAll('[data-game-secs]'),function(e){e.textContent=GAME_SECS[e.getAttribute('data-game-secs')].toFixed(1)});
var part='travel', songs={travel:[],activation:[]}, locked={travel:false,activation:false};
function budget(p){return BUDGETS[p||part]}
var SEMI=[0,2,4,5,7,9,11];
var NAT={0:[0,0],1:[0,1],2:[1,0],3:[1,1],4:[2,0],5:[3,0],6:[3,1],7:[4,0],8:[4,1],9:[5,0],10:[5,1],11:[6,0]};
var YB=150, SMIN=21, SMAX=48, X0=96, P_LO=C.P_LO, P_HI=C.P_HI;   /* the staff's steps run C3 to B6, the pitches the server allows */
var $=function(id){return document.getElementById(id)};
var notes=songs.travel, sel=-1, brush={dur:8,vol:0x46}, xs=[], playIdx=-1, hexDirty=false, listeners=[];
var hex2=C.hex2, midiOf=C.midiOf, nameOf=C.nameOf;
function stepOf(m){var pc=((m%12)+12)%12,oct=Math.floor(m/12)-1,n=NAT[pc];return {step:oct*7+n[0],sharp:n[1]}}
function midiOfStep(s){var o=Math.floor(s/7);return 12*(o+1)+SEMI[s-o*7]}
function yOf(s){return YB-(s-30)*5}
function stepAtY(y){return Math.max(SMIN,Math.min(SMAX,Math.round((YB-y)/5+30)))}
function pOfMidi(m){return BASE+(m-74)}
function validP(p){if(p<P_LO||p>P_HI)return false;var s=stepOf(midiOf(p)).step;return s>=SMIN&&s<=SMAX}
function say(t,err){var m=$('msg');m.textContent=t||'';m.className='status'+(err?' err':'')}
function hexOfNotes(ns){return C.encode(ns).map(function(c){return hex2(c.b)}).join(' ')}
function currentHex(){return hexOfNotes(notes)}
function hexOf(p){return hexOfNotes(songs[p])}
/* What is wrong with a part, for the Submit button and Record, or '' */
function problem(p){
  var ns=songs[p],n=C.encode(ns).length-budget(p);
  if(!ns.length)return '';
  if(n>0)return (p==='travel'?'Travel tune':'Weathervane tune')+' is '+n+(n===1?' byte':' bytes')+' over';
  if(p==='activation'&&ns[0].dur>C.FIRST_NOTE_MAX)return 'Weathervane tune\u2019s first note is over '+C.FIRST_NOTE_MAX+' ticks';
  return '';
}
function info(p){var ns=songs[p];return {hex:hexOf(p),n:ns.length,bytes:C.encode(ns).length,budget:budget(p),problem:problem(p)}}
/* A part that is read-only: while editing a tune, the part this person may not change */
var LOCK_MSG='You can\u2019t change this part of the tune you are editing.';
function guard(){if(locked[part]){say(LOCK_MSG,true);return false}return true}

/* A note at volume 0 is a rest: it is drawn as a rest symbol on the middle line. (Volume 1 is just quiet.) */
var REST_PATH='<path d="M2.2 0L8.4 7.6C6.2 9.6 5.6 12.2 7.6 15L9.2 17C6.6 15.8 3.6 16.6 4.4 20C4.8 22.2 6.2 24 7.4 25.6C3.6 24.2 1 21.6 1.8 18.4C2.4 15.8 5 15.2 6.6 15.8L1.4 9.4C3.8 7.6 4.6 4.6 2.2 0Z"/>';
var REST_Y=YB-20;
function isRest(n){return n.vol===0}
var FLAGS={'8th':1,'16th':2,'32nd':3,'64th':4,'128th':4};
/* A note drawn from its length: open head for half and whole, no stem on a whole, flags for
   8th and shorter, and one or two dots. On a line, a dot sits in the space above. */
function noteSvg(cx,cy,st,v,col){
  var open=v.base==='Half'||v.base==='Whole',k=FLAGS[v.base]||0,h='';
  h+='<ellipse cx="'+cx+'" cy="'+cy+'" rx="'+(v.base==='Whole'?7.4:6.5)+'" ry="4.6" transform="rotate(-20 '+cx+' '+cy+')" style="fill:'+(open?'var(--surface)':col)+';stroke:'+col+';stroke-width:1.6"/>';
  if(v.base!=='Whole'){
    var up=st<34,sx=up?cx+6:cx-6,len=30+Math.max(0,k-2)*6,end=up?cy-len:cy+len;
    h+='<line x1="'+sx+'" x2="'+sx+'" y1="'+cy+'" y2="'+end+'" style="stroke:'+col+';stroke-width:1.3"/>';
    for(var f=0;f<k;f++){
      var fy=up?end+f*6:end-f*6;
      h+='<path d="M'+sx+' '+fy+(up?' c0.6 4.6 7.2 5.6 5.6 12.6':' c0.6 -4.6 7.2 -5.6 5.6 -12.6')+'" style="fill:none;stroke:'+col+';stroke-width:1.6;stroke-linecap:round"/>';
    }
  }
  var dy=st%2===0?cy-5:cy;
  for(var d=0;d<v.dots;d++)h+='<circle cx="'+(cx+12+d*5)+'" cy="'+dy+'" r="1.8" style="fill:'+col+'"/>';
  return h;
}
/* A rest drawn from its length: whole hangs from the fourth line, half sits on the middle line,
   quarter is the usual squiggle, 8th and shorter have one blob per flag. */
function restSvg(cx,v,col){
  var h='',top=YB-30;
  if(v.base==='Whole')h+='<rect x="'+(cx-6)+'" y="'+top+'" width="12" height="5" style="fill:'+col+'"/>';
  else if(v.base==='Half')h+='<rect x="'+(cx-6)+'" y="'+(YB-25)+'" width="12" height="5" style="fill:'+col+'"/>';
  else if(v.base==='Quarter')h+='<g transform="translate('+(cx-6.5)+','+(REST_Y-17)+') scale(1.3)" style="fill:'+col+'">'+REST_PATH+'</g>';
  else{
    var k=FLAGS[v.base]||1,y0=YB-28,y1=y0+12+6*(k-1),x0=cx+4,x1=cx-1+(k>2?-(k-2)*2:0);
    h+='<line x1="'+x0+'" y1="'+y0+'" x2="'+x1+'" y2="'+y1+'" style="stroke:'+col+';stroke-width:1.5;stroke-linecap:round"/>';
    for(var f=0;f<k;f++){
      var t=(f*6)/(y1-y0),px=x0+(x1-x0)*t,py=y0+f*6,bx=px-6.5,by=py+2.2;
      h+='<circle cx="'+bx+'" cy="'+by+'" r="2.4" style="fill:'+col+'"/><path d="M'+bx+' '+(by+1)+' Q'+(px-2.5)+' '+(py+3.5)+' '+px+' '+py+'" style="fill:none;stroke:'+col+';stroke-width:1.4"/>';
    }
  }
  for(var d=0;d<v.dots;d++)h+='<circle cx="'+(cx+11+d*5)+'" cy="'+(YB-25)+'" r="1.8" style="fill:'+col+'"/>';
  return h;
}
/* The same shapes, small, for the Length buttons */
function noteIcon(base){
  var k=FLAGS[base]||0,open=base==='Half'||base==='Whole',g='';
  g+='<ellipse cx="8" cy="25" rx="'+(base==='Whole'?7:6.2)+'" ry="4.5" transform="rotate(-20 8 25)" style="fill:'+(open?'none':'currentColor')+';stroke:currentColor;stroke-width:1.6"/>';
  if(base!=='Whole')g+='<line x1="13.8" y1="23.5" x2="13.8" y2="2" style="stroke:currentColor;stroke-width:1.6"/>';
  for(var f=0;f<k;f++)g+='<path d="M13.8 '+(2+f*5.5)+' c0.5 3.6 6 4.4 4.6 9.6" style="fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round"/>';
  return '<svg width="16" height="24" viewBox="0 0 22 32" aria-hidden="true">'+g+'</svg>';
}
var CLEF='<g transform="translate(0,40)" style="stroke:var(--ink);stroke-width:1.8;fill:none;stroke-linecap:round"><path d="M30 58 L30 120 C30 127 22 127 22 122"/><path d="M30 60 C25 52 31 48 34 54 C36 60 31 68 22 80 C14 92 14 104 22 108 C31 112 36 102 31 97 C27 93 20 96 22 102"/></g>';
function render(){
  songs[part]=notes;
  var BUDGET=budget(), cells=C.encode(notes), cost={};
  cells.forEach(function(c){if(c.n>=0)cost[c.n]=(cost[c.n]||0)+1});
  var x=X0, h='';xs=[];
  var gaps=notes.map(function(n){return 36+Math.min(n.dur,96)*0.45});
  gaps.forEach(function(g){xs.push(x+14);x+=g});
  var W=Math.max(380,x+36);
  for(var k=0;k<5;k++)h+='<line x1="8" x2="'+(W-8)+'" y1="'+(YB-k*10)+'" y2="'+(YB-k*10)+'" style="stroke:var(--ink);stroke-width:.8"/>';
  h+='<line x1="8" x2="8" y1="'+(YB-40)+'" y2="'+YB+'" style="stroke:var(--ink);stroke-width:.8"/>'+CLEF;
  var labs=[['pitch',226],['length',240],['volume',254],['bytes',268]];
  labs.forEach(function(l){h+='<text x="8" y="'+l[1]+'" style="font:11px var(--sans);fill:var(--muted)">'+l[0]+'</text>'});
  notes.forEach(function(n,i){
    var m=midiOf(n.p), si=stepOf(m), st=Math.max(SMIN,Math.min(SMAX,si.step)), bad=st!==si.step;
    var cx=xs[i], cy=yOf(st), on=i===sel, col=on?'var(--pitch)':(i===playIdx?'var(--len)':'var(--ink)');
    var val=C.noteValue(n.dur);
    if(isRest(n)){
      if(on)h+='<rect x="'+(cx-14)+'" y="'+(REST_Y-21)+'" width="28" height="42" rx="6" style="fill:var(--pitch);opacity:.14"/>';
      h+='<g class="rest" data-value="'+val.name+'">'+restSvg(cx,val,col)+'</g>';
    }else{
    if(st<=28)for(var s=28;s>=st;s-=2)h+='<line x1="'+(cx-10)+'" x2="'+(cx+10)+'" y1="'+yOf(s)+'" y2="'+yOf(s)+'" style="stroke:var(--ink);stroke-width:.8"/>';
    if(st>=40)for(var s2=40;s2<=st;s2+=2)h+='<line x1="'+(cx-10)+'" x2="'+(cx+10)+'" y1="'+yOf(s2)+'" y2="'+yOf(s2)+'" style="stroke:var(--ink);stroke-width:.8"/>';
    if(on)h+='<rect x="'+(cx-18)+'" y="'+(cy-14)+'" width="36" height="28" rx="6" style="fill:var(--pitch);opacity:.14"/>';
    if(si.sharp)h+='<text x="'+(cx-17)+'" y="'+(cy+5)+'" style="font:15px var(--sans);fill:'+col+'">&#9839;</text>';
    h+='<g class="note" data-value="'+val.name+'">'+noteSvg(cx,cy,st,val,col)+'</g>';
    }
    h+='<rect x="'+(cx-10)+'" y="205" width="'+(gaps[i]-8)+'" height="5" rx="2" style="fill:'+(on?'var(--len)':'var(--line)')+'"/>';
    var tc=bad?'var(--bad)':(on?'var(--pitch)':'var(--ink)');
    h+='<text x="'+cx+'" y="226" text-anchor="middle" style="font:500 12px var(--mono);fill:'+(isRest(n)?'var(--muted)':tc)+'">'+(isRest(n)?'rest':nameOf(m))+'</text>';
    var longFirst=i===0&&part==='activation'&&n.dur>C.FIRST_NOTE_MAX;   /* the echo plays it 8 ticks longer */
    if(longFirst)h+='<text class="firstlong" x="'+(cx-12)+'" y="16" style="font:600 12px var(--sans);fill:var(--bad)">First note: at most '+C.FIRST_NOTE_MAX+' ticks</text>';
    h+='<text x="'+cx+'" y="240" text-anchor="middle" style="font:'+(longFirst?'700 ':'')+'12px var(--mono);fill:'+(longFirst?'var(--bad)':'var(--len)')+'">'+n.dur+'</text>';
    h+='<text x="'+cx+'" y="254" text-anchor="middle" style="font:12px var(--mono);fill:var(--vol)">$'+hex2(n.vol)+'</text>';
    h+='<text x="'+cx+'" y="268" text-anchor="middle" style="font:12px var(--mono);fill:var(--muted)">'+cost[i]+'</text>';
  });
  h+='<line x1="'+(x+8)+'" x2="'+(x+8)+'" y1="'+(YB-40)+'" y2="'+YB+'" style="stroke:var(--ink);stroke-width:1.2"/><line x1="'+(x+12)+'" x2="'+(x+12)+'" y1="'+(YB-40)+'" y2="'+YB+'" style="stroke:var(--ink);stroke-width:3"/>';
  if(!notes.length)h+='<text x="'+X0+'" y="'+(YB-15)+'" style="font:14px var(--sans);fill:var(--muted)">Click the staff to add a note.</text>';
  var s=$('staff');s.setAttribute('width',W);s.setAttribute('height',282);s.setAttribute('viewBox','0 0 '+W+' 282');s.innerHTML=h;
  // details: byte cells, counts and the hex box
  var total=cells.length, over=total>BUDGET, ch='';
  cells.forEach(function(c,i){
    var cls='cell '+c.role+(c.n===sel&&c.n>=0?' sel':'')+(i>=BUDGET?' over':'');
    ch+='<div class="'+cls+'" title="'+c.role+'"><b>'+hex2(c.b)+'</b><i>'+c.l+'</i></div>';
  });
  for(var f=total;f<BUDGET;f++)ch+='<div class="cell free"><b>--</b><i>free</i></div>';
  $('cells').innerHTML=ch;
  var noRvb=part==='travel'&&!over&&!C.hasReverb(total);   /* past 21 bytes the tune takes the reverb's space */
  document.querySelectorAll('.rvtag').forEach(function(t){t.hidden=!noRvb});
  if(!(hexDirty&&document.activeElement===$('hex'))){$('hex').value=currentHex();hexDirty=false}
  $('total').textContent=notes.length+(notes.length===1?' note':' notes')+' · about '+secsOf(notes).toFixed(1)+' s (the game\u2019s: '+GAME_SECS[part].toFixed(1)+' s)';
  var tb=$('totalBytes');tb.textContent=total+' of '+BUDGET+' bytes'+(over?' · '+(total-BUDGET)+' over':'');tb.className=over?'over':'';
  $('writesAt').textContent=WRITES[part];
  $('insTravel').classList.toggle('off',!(part==='activation'&&songs.travel.length&&!locked.activation));
  $('staff').classList.toggle('locked',locked[part]);
  syncControls();
  var st=state();listeners.forEach(function(fn){fn(st)});
}
function state(){return {part:part,travel:info('travel'),activation:info('activation')}}
function syncControls(){
  var n=sel>=0?notes[sel]:null;
  $('selname').textContent=n?(isRest(n)?'Rest':nameOf(midiOf(n.p)))+' ($'+hex2(n.p)+')':'No note selected';
  var first=n&&sel===0&&part==='activation',long=first&&n.dur>C.FIRST_NOTE_MAX;
  $('selinfo').textContent=!n?'Click a note on the staff to edit it.'
    :first?(long?'Too long: ':'')+'the first note can be at most '+C.FIRST_NOTE_MAX+' ticks, because the game\u2019s echo plays it '+C.ECHO_DELAY+' ticks longer.':'';
  $('selinfo').className='small '+(long?'baderr':'muted');
  var d=n?n.dur:brush.dur, v=n?n.vol:brush.vol;
  if(document.activeElement!==$('dur'))$('dur').value=d;
  if(document.activeElement!==$('vol'))$('vol').value=v;
  ['semiDn','semiUp','octDn','octUp','del'].forEach(function(id){$(id).disabled=!n||locked[part]});
  var val=C.noteValue(d),plainOrDotted=val.exact&&val.dots<2;
  Array.prototype.forEach.call($('chips').querySelectorAll('[data-base]'),function(b){b.setAttribute('aria-pressed',String(plainOrDotted&&b.dataset.base===val.base))});
  var dot=$('dotted');dot.setAttribute('aria-pressed',String(plainOrDotted&&val.dots===1));dot.disabled=val.base==='Whole';
  $('durName').textContent='= '+val.name+(val.exact?'':' (tied)');
  Array.prototype.forEach.call($('vchips').children,function(b){b.setAttribute('aria-pressed',String(+b.dataset.v===v))});
}

/* One button plays, pauses and resumes the staff. Anything else that plays (a sidebar tune)
   stops this, and the button goes back to Play. */
var PLAY_ICON='<path d="M3 1.5v9l7-4.5z"/>',PAUSE_ICON='<path d="M2.5 1.5h2.5v9H2.5zM7 1.5h2.5v9H7z"/>',playState='idle';
function paintPlay(st){
  playState=st;var b=$('play');
  b.querySelector('svg').innerHTML=st==='playing'?PAUSE_ICON:PLAY_ICON;
  b.setAttribute('aria-pressed',st==='playing'?'true':'false');   /* pops back up on pause, as on stop */
  b.setAttribute('aria-label',st==='playing'?'Pause':st==='paused'?'Play (resume)':'Play the tune');
  $('playWord').textContent=st==='playing'?'Pause':'Play';
  $('playTip').textContent=st==='playing'?'Pause':st==='paused'?'Resume':'Play / pause';
}
function playAll(){
  if(playState!=='idle'&&C.playing()){
    if(C.paused()){C.resume();paintPlay('playing')}else{C.pause();paintPlay('paused')}
    return;
  }
  if(!notes.length)return;
  try{
    C.play(notes,function(k){
      if(k===-1){playIdx=-1;paintPlay('idle')}else playIdx=k;
      render();
    });
    if(C.playing())paintPlay('playing');
  }catch(e){say('Audio could not start in this browser.',true)}
}
function preview(i){C.preview(notes[i])}

function pos(e){var r=$('staff').getBoundingClientRect();return {x:e.clientX-r.left,y:e.clientY-r.top}}
var dragging=false,lastStep=null;
function hit(x,y){
  for(var i=0;i<notes.length;i++){
    var si=stepOf(midiOf(notes[i].p)),st=Math.max(SMIN,Math.min(SMAX,si.step));
    var hy=isRest(notes[i])?REST_Y:yOf(st),tol=isRest(notes[i])?16:11;
    if(Math.abs(x-xs[i])<=16&&Math.abs(y-hy)<=tol)return i;
    if(y>=200&&Math.abs(x-xs[i])<=16)return i;
  }
  return -1;
}
var RANGE_MSG='That pitch is outside the range the staff supports ($91 to $C0).';
function setPitchFromStep(st){
  var p=pOfMidi(midiOfStep(st));
  if(!validP(p)){say(RANGE_MSG,true);return false}
  notes[sel].p=p;return true;
}
function act(q){
  if(q.x<X0-20&&hit(q.x,q.y)<0)return false;
  say('');
  var i=hit(q.x,q.y);
  if(locked[part]){if(i>=0){sel=i;render();preview(i)}else say(LOCK_MSG,true);return true}
  if(i>=0){sel=i;dragging=q.y<200&&!isRest(notes[i]);lastStep=null;render();preview(i)}
  else if(q.y<198){
    var st=stepAtY(q.y),p=pOfMidi(midiOfStep(st));
    if(!validP(p)){say(RANGE_MSG,true);return false}
    var idx=0;xs.forEach(function(xx){if(xx<q.x)idx++});
    notes.splice(idx,0,{p:p,dur:brush.dur,vol:brush.vol});sel=idx;dragging=true;lastStep=st;render();preview(idx);
  }
  return true;
}
var tp=null;
$('staff').addEventListener('pointerdown',function(e){
  var q=pos(e);
  if(e.pointerType==='touch'){
    /* Touch: wait to see whether this is a tap, a vertical drag on a note, or a horizontal scroll */
    tp={id:e.pointerId,x:q.x,y:q.y,i:hit(q.x,q.y),drag:false,moved:false};
    return;
  }
  if(!act(q))return;
  e.preventDefault();
  try{$('staff').setPointerCapture(e.pointerId)}catch(err){}
  $('staff').focus({preventScroll:true});
});
$('staff').addEventListener('pointermove',function(e){
  if(tp&&e.pointerId===tp.id&&!tp.drag){
    var q=pos(e),dx=Math.abs(q.x-tp.x),dy=Math.abs(q.y-tp.y);
    if(!tp.decided&&(dx>8||dy>8)){
      tp.decided=true;tp.moved=true;
      /* Only a note that is already selected can be dragged, and only by a clearly vertical move. Everything else is a scroll. */
      if(tp.i>=0&&tp.i===sel&&tp.y<200&&dy>dx*1.5&&!locked[part]){
        tp.drag=true;dragging=true;lastStep=null;say('');
        try{$('staff').setPointerCapture(e.pointerId)}catch(err){}
      }
    }
    return;
  }
  if(!dragging||sel<0)return;
  var st=stepAtY(pos(e).y);if(st===lastStep)return;
  var old=notes[sel].p;lastStep=st;
  if(setPitchFromStep(st)){if(notes[sel].p!==old){render();preview(sel)}}
});
$('staff').addEventListener('pointerup',function(e){
  var t=tp;tp=null;
  if(t&&e.pointerId===t.id&&!t.drag&&!t.moved){act(pos(e))}
  dragging=false;
});
$('staff').addEventListener('pointercancel',function(){tp=null;dragging=false});

function edit(fn){if(sel<0||!guard())return;fn(notes[sel]);render()}
function shift(d){
  if(sel<0||!guard())return;var p=notes[sel].p+d;
  if(!validP(p)){say(RANGE_MSG,true);return}
  say('');notes[sel].p=p;render();preview(sel);
}
function clampInt(v,lo,hi,dflt){v=parseInt(v,10);return isNaN(v)?dflt:Math.max(lo,Math.min(hi,v))}
$('semiUp').onclick=function(){shift(1)};$('semiDn').onclick=function(){shift(-1)};
$('octUp').onclick=function(){shift(12)};$('octDn').onclick=function(){shift(-12)};
$('del').onclick=function(){if(sel<0||!guard())return;notes.splice(sel,1);sel=Math.min(sel,notes.length-1);render()};
$('dur').oninput=function(){var v=clampInt(this.value,1,127,brush.dur);brush.dur=v;if(sel<0)syncControls();else edit(function(n){n.dur=v})};
$('vol').oninput=function(){var v=clampInt(this.value,0,127,brush.vol);brush.vol=v;edit(function(n){n.vol=v})};
$('dur').onblur=$('vol').onblur=syncControls;
var REST_MSG='Rest: volume 0 is silent. Changing volume costs 3 bytes, and so does changing back, so a rest in the middle of a tune uses about 6 bytes.';
function chip(parent,v,label,fn){var b=document.createElement('button');b.type='button';b.className='chip';b.textContent=label;b.dataset.v=v;b.setAttribute('aria-pressed','false');b.onclick=fn;parent.appendChild(b);return b}
/* Length: six plain values plus a Dotted switch (Quarter + Dotted = 48). A whole note cannot be
   dotted (the longest length is 127). */
function setDur(v){brush.dur=v;if(sel>=0&&!guard())return;if(sel>=0)notes[sel].dur=v;render()}
function curDur(){return sel>=0?notes[sel].dur:brush.dur}
var LENGTHS=[['32nd',4],['16th',8],['8th',16],['Quarter',32],['Half',64],['Whole',127]];
LENGTHS.forEach(function(l){
  var b=chip($('chips'),l[1],'',function(){
    var dotted=$('dotted').getAttribute('aria-pressed')==='true'&&l[1]!==127;
    setDur(dotted?l[1]*3/2:l[1]);
  });
  b.className='chip ic';b.title=l[1]+' ticks';b.innerHTML=noteIcon(l[0])+'<span>'+l[0]+'</span>';b.dataset.base=l[0];
});
(function(){
  var sep=document.createElement('span');sep.className='chipsep';$('chips').appendChild(sep);
  var b=chip($('chips'),0,'Dotted \u00B7',function(){
    var v=C.noteValue(curDur());
    if(v.base==='Whole')return;
    var plain=v.base==='Whole'?127:v.ticks;
    var next=v.exact&&v.dots===1?plain:plain*3/2;
    if(next===Math.floor(next))setDur(next);   /* a 128th (1 tick) cannot be dotted */
  });
  b.id='dotted';b.title='Dotted: half as long again';
})();
[0,40,70,100].forEach(function(v){
  var b=chip($('vchips'),v,String(v),function(){brush.vol=v;if(sel>=0&&!guard())return;if(sel>=0)notes[sel].vol=v;render()});
  if(v===0){b.title=REST_MSG;b.setAttribute('aria-label','Rest (volume 0)');b.innerHTML='<svg width="10" height="22" viewBox="0 0 10 26" aria-hidden="true">'+REST_PATH+'</svg>'}
});
$('play').onclick=playAll;
/* Esc hides the transport tooltips until the pointer or focus moves on. */
(function(){
  var d=$('deck');if(!d)return;
  d.addEventListener('keydown',function(e){if(e.key==='Escape')d.classList.add('notip')});
  d.addEventListener('mouseleave',function(){d.classList.remove('notip')});
  d.addEventListener('focusout',function(){d.classList.remove('notip')});
})();
$('eject').onclick=function(){
  if(!guard())return;
  if(notes.length&&!confirm('Clear the '+(part==='travel'?'travel tune':'weathervane tune')+'? Every note on the staff is cleared.'))return;
  window.Flute.clear();
};
/* The switch above the staff: which part the staff shows. */
function setPart(p){
  if(p===part||!songs[p])return;
  C.stop();songs[part]=notes;part=p;notes=songs[p];sel=-1;hexDirty=false;say('');
  Array.prototype.forEach.call(document.querySelectorAll('[data-part]'),function(b){
    var on=b.getAttribute('data-part')===p;b.setAttribute('aria-selected',String(on));b.tabIndex=on?0:-1});
  $('staff').setAttribute('aria-label',(p==='travel'?'Travel tune':'Weathervane tune')+'. '+STAFF_LABEL);
  render();
}
var STAFF_LABEL=$('staff').getAttribute('aria-label');
Array.prototype.forEach.call(document.querySelectorAll('[data-part]'),function(b){
  b.onclick=function(){setPart(b.getAttribute('data-part'))};
  b.onkeydown=function(e){
    if(e.key!=='ArrowLeft'&&e.key!=='ArrowRight')return;
    e.preventDefault();var p=part==='travel'?'activation':'travel';setPart(p);
    document.querySelector('[data-part="'+p+'"]').focus();
  };
});
/* Insert travel tune: its notes go after the selected note, or at the end (on an empty staff, a copy). */
$('insTravel').onclick=function(){
  if(part!=='activation'||!guard()||!songs.travel.length)return;
  var add=songs.travel.map(function(n){return {p:n.p,dur:n.dur,vol:n.vol}}),at=sel>=0?sel+1:notes.length;
  Array.prototype.splice.apply(notes,[at,0].concat(add));sel=at+add.length-1;render();
  say(add.length+(add.length===1?' note':' notes')+' from the travel tune inserted.');
};
/* Each tab's ⓘ: tap or click opens its note; Esc, another tap, or a click elsewhere closes it. */
(function(){
  var cells=document.querySelectorAll('.pcell');
  function close(except){Array.prototype.forEach.call(cells,function(c){if(c!==except){c.classList.remove('open');c.querySelector('.pinfo').setAttribute('aria-expanded','false')}})}
  Array.prototype.forEach.call(cells,function(c){
    var b=c.querySelector('.pinfo');
    b.onclick=function(e){e.stopPropagation();var open=!c.classList.contains('open');close(c);c.classList.toggle('open',open);b.setAttribute('aria-expanded',String(open))};
  });
  document.addEventListener('click',function(e){if(!e.target.closest||!e.target.closest('.pcell .tip'))close(null)});
  document.addEventListener('keydown',function(e){if(e.key==='Escape')close(null)},true);
})();

/* ---- details: hex box, copy, link ---- */
function copyText(t,ok,fallback){
  try{navigator.clipboard.writeText(t).then(function(){say(ok)},fallback)}catch(e){fallback()}
}
$('copy').onclick=function(){var t=currentHex();copyText(t,'',function(){$('hex').select();say('Select the text and copy it.')})};
function query(){return '?t='+C.compact(hexOf('travel'))+(songs.activation.length?'&a='+C.compact(hexOf('activation')):'')}
function shareUrl(){return location.origin+'/'+query()}
$('share').onclick=function(){
  var bad=problem('travel')||problem('activation');
  if(bad){say(bad+', so it cannot be shared yet.',true);return}
  var u=shareUrl(),w=$('linkWord');
  copyText(u,'',function(){prompt('Copy this link:',u)});
  w.textContent='Copied';clearTimeout(w.t);w.t=setTimeout(function(){w.textContent='Link'},1500);
};
function load(s){try{notes=C.parseHex(s);sel=-1;hexDirty=false;say('');render();return true}catch(e){say(e.message,true);return false}}
/* Put a tune into a part ('' empties it), whichever part the staff shows. */
function loadPart(p,s){
  if(p===part)return s?load(s):(notes=[],sel=-1,render(),true);
  try{songs[p]=s?C.parseHex(s):[];render();return true}catch(e){say(e.message,true);return false}
}
$('hex').oninput=function(){hexDirty=true};
$('hex').onkeydown=function(e){
  if(e.key==='Enter'){e.preventDefault();if(guard())load(this.value)}
  else if(e.key==='Escape'){hexDirty=false;this.value=currentHex()}
};
$('hex').onblur=function(){if(hexDirty&&this.value.trim()===currentHex()){hexDirty=false}};
$('load').onclick=function(){if(guard())load($('hex').value)};
$('hexClear').onclick=function(){var h=$('hex');h.value='';hexDirty=true;h.focus()};
$('reset').onclick=function(){if(guard())load(ORIGINALS[part])};
$('detailsBtn').onclick=function(){
  var d=$('details'),open=d.hidden;d.hidden=!open;
  this.setAttribute('aria-expanded',String(open));this.textContent=open?'Hide':'Show';
};

document.addEventListener('keydown',function(e){
  var t=e.target.tagName;if(t==='INPUT'||t==='TEXTAREA'||t==='SELECT'||t==='BUTTON'||t==='SUMMARY'||t==='A')return;
  var k=e.key;
  if(k==='ArrowLeft'&&notes.length){sel=sel<=0?0:sel-1;render();preview(sel)}
  else if(k==='ArrowRight'&&notes.length){sel=Math.min(notes.length-1,sel+1);render();preview(sel)}
  else if(k==='ArrowUp'){shift(e.shiftKey?12:1)}
  else if(k==='ArrowDown'){shift(e.shiftKey?-12:-1)}
  else if(k==='Delete'||k==='Backspace'){$('del').onclick()}
  else if(k==='Enter'&&sel>=0){preview(sel)}
  else if(k===' '){playAll()}
  else return;
  e.preventDefault();
});


/* Esc hides the "No reverb" tooltip until the pointer or focus moves on. */
document.querySelectorAll('.rvtag').forEach(function(t){
  t.addEventListener('keydown',function(e){if(e.key==='Escape')t.classList.add('notip')});
  t.addEventListener('mouseleave',function(){t.classList.remove('notip')});
  t.addEventListener('focusout',function(){t.classList.remove('notip')});
});

/* ---- Record: patch your own ROM (works for any tune, in the library or not) ----
   The server says what to check and write (/api/rom-patch, from services/tune.py, the same
   writes as IPS files): the travel tune, and the weathervane tune and its echo when there is
   one (without one, the ROM's weathervane tune is left alone). The ROM file itself stays in
   this browser tab. */
function hexAt(o){return '0x'+o.toString(16).toUpperCase()}
function bytesOf(h){return h.split(' ').map(function(x){return parseInt(x,16)})}
function romPlan(){
  var q='hex='+encodeURIComponent(C.compact(hexOf('travel')));
  if(songs.activation.length)q+='&activation='+encodeURIComponent(C.compact(hexOf('activation')));
  return fetch('/api/rom-patch?'+q,{credentials:'same-origin'})
    .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Could not build the patch.');return j})},
          function(){throw new Error('Could not reach the server to build the patch. Check your connection and try again.')});
}
function patchRom(buf,name,plan){
  var rom=new Uint8Array(buf),size=rom.length,h=size%1024;
  if(h!==0&&h!==512)throw new Error('That file does not look like a SNES ROM (its size is not a whole number of 1 KB blocks, with or without a 512-byte header).');
  if(size>16*1024*1024)throw new Error('That file is too large to be an A Link to the Past ROM.');
  if(size-h<0x100000)throw new Error('That ROM is smaller than 1 MB, so it is not A Link to the Past.');
  plan.checks.forEach(function(c){
    var at=c.at+h,ok=c.want.some(function(w){return bytesOf(w).every(function(b,k){return rom[at+k]===b})});
    if(!ok)throw new Error('This ROM does not have '+c.what+' where expected ('+hexAt(at)+' should hold '+c.want.join(' or ')+'). It may be a different version or region, so nothing was patched.');
  });
  plan.writes.forEach(function(w){rom.set(bytesOf(w.bytes),w.at+h)});
  var n=size-h;
  if(n>=0x80000&&(n&(n-1))===0){
    var c=0x7FDC+h,old=rom[c]|(rom[c+1]<<8),oc=rom[c+2]|(rom[c+3]<<8);
    if(((old^oc)&0xFFFF)===0xFFFF){
      rom[c]=0xFF;rom[c+1]=0xFF;rom[c+2]=0;rom[c+3]=0;
      var t=0;for(var j=h;j<size;j++)t+=rom[j];
      t&=0xFFFF;var cm=t^0xFFFF;
      rom[c]=cm&255;rom[c+1]=cm>>8;rom[c+2]=t&255;rom[c+3]=t>>8;
    }
  }
  var m=/^(.*?)(\.[A-Za-z0-9]+)?$/.exec(name||'rom.sfc'),base=(m[1]||'rom').replace(/[^\p{L}\p{N} ._-]/gu,'').trim()||'rom',ext=m[2]||'.sfc';
  return {blob:new Blob([rom],{type:'application/octet-stream'}),name:base+'-flute'+ext};
}
$('patch').onclick=function(){$('romfile').click()};
$('romfile').onchange=function(){
  var f=this.files&&this.files[0];this.value='';
  if(!f)return;
  var r=new FileReader();
  r.onerror=function(){say('Could not read that file.',true)};
  r.onload=function(){
    if(!songs.travel.length){say('Add notes to the travel tune first.',true);return}
    var bad=problem('travel')||problem('activation');
    if(bad){say(bad+', so it would spill into other data.',true);return}
    romPlan().then(function(plan){var out=patchRom(r.result,f.name,plan);C.download(out.blob,out.name);say('Patched '+(songs.activation.length?'the travel tune and the weathervane tune':'the travel tune')+'. Saved as '+out.name+'.')})
      .catch(function(e){say(e.message,true)});
  };
  r.readAsArrayBuffer(f);
};

window.Flute={
  load:load,
  loadPart:loadPart,
  hex:currentHex,
  hexOf:hexOf,
  part:function(){return part},
  setPart:setPart,
  state:state,
  query:query,
  problem:problem,
  /* lock(part, on): make a part read-only (while editing, a part this person may not change) */
  lock:function(p,on){if(locked[p]!==!!on){locked[p]=!!on;render()}},
  say:say,
  clear:function(){C.stop();notes=[];sel=-1;hexDirty=false;render();say('')},
  showStaff:function(){$('staff').scrollIntoView({behavior:'smooth',block:'center'})},
  /* fn(state) runs after every change: {part, travel: {hex, n, bytes, budget, problem}, activation: {...}} */
  onChange:function(fn){listeners.push(fn);fn(state())}
};
/* /?t=<travel tune hex>&a=<weathervane tune hex>: a shared link or the library's title link */
(function(){
  var q=null;try{q=new URLSearchParams(location.search)}catch(e){}
  function read(key,p){
    var t=q&&q.get(key);
    if(!(t&&/^[0-9a-fA-F]+$/.test(t)&&t.length>=2&&t.length<=budget(p)*2&&t.length%2===0))return t?'bad':null;
    try{var ns=C.parseHex(t.match(/../g).join(' '));if(!ns.length)return 'bad';songs[p]=ns;return 'ok'}catch(e){return 'bad'}
  }
  var t=read('t','travel'),a=t==='ok'?read('a','activation'):null;
  if(t!=='ok')songs.travel=C.parseHex(ORIGINALS.travel);
  notes=songs.travel;sel=-1;render();
  if(t==='bad'||a==='bad')say('The shared link has a tune that could not be read'+(t==='bad'?', so the original was loaded.':'.'),true);
})();
})();

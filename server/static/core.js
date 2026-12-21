/* Shared tune code: byte format and playback. Used by every page that plays a tune.
   (IPS patches and Record's ROM writes come from the server: services/tune.py) */
(function(){
/* The limits come from the server (services/tune.py, via the tuneRules block in base.html), so
   they are written down in one place. Patching a ROM is also the server's: see /api/rom-patch. */
var RULES=JSON.parse(document.getElementById('tuneRules').textContent);
var BUDGET=RULES.max_bytes, REVERB_MAX_TUNE=RULES.reverb_max_tune;   /* past REVERB_MAX_TUNE bytes a tune has no reverb */
/* The flute activation song (played when the flute is first used at the weathervane) has its own
   room. The game builds an echo from it 8 ticks behind, so its first note may not be too long.
   Playback here is the song alone. */
var ACT_BUDGET=RULES.activation_max_bytes, ECHO_DELAY=RULES.echo_delay, FIRST_NOTE_MAX=RULES.first_note_max;
var P_LO=RULES.pitch_lo, P_HI=RULES.pitch_hi;     /* the pitches the staff supports */
var NOTE_LO=RULES.note_lo, NOTE_HI=RULES.note_hi; /* what the engine reads as a note */
var BASE=0xAB, ANCHOR=74 /* $AB = D5 */, HDR=[0xE0,0x0D], MS_TICK_DEFAULT=8.5;   /* measured against the game */
/* Milliseconds per tick for playback. To change the speed, change MS_TICK_DEFAULT above. */
var MS_TICK=MS_TICK_DEFAULT;
function msTick(){return MS_TICK}
var NAMES=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
function hex2(n){return (n<16?'0':'')+n.toString(16).toUpperCase()}
function midiOf(p){return ANCHOR+(p-BASE)}
function nameOf(m){return NAMES[((m%12)+12)%12]+(Math.floor(m/12)-1)}

/* notes -> byte cells, writing length and volume only when they change */
function encode(notes){
  var c=[],cd=null,cv=null;
  HDR.forEach(function(b){c.push({b:b,role:'hdr',n:-1,l:'inst'})});   /* E0 0D: both bytes set the instrument */
  notes.forEach(function(nt,i){
    var needVol=cv===null||nt.vol!==cv, needDur=needVol||nt.dur!==cd;
    if(needDur)c.push({b:nt.dur,role:'dur',n:i,l:'len'});
    if(needVol)c.push({b:nt.vol,role:'vol',n:i,l:'vol'});
    c.push({b:nt.p,role:'note',n:i,l:nameOf(midiOf(nt.p))});
    cd=nt.dur;cv=nt.vol;
  });
  c.push({b:0,role:'end',n:-1,l:'end'});
  return c;
}
function parseHex(str){
  var t=String(str||'').replace(/0x/gi,'').replace(/[^0-9a-fA-F]/g,'');
  if(!t.length)throw new Error('Nothing to load.');
  if(t.length%2)throw new Error('Use two hex digits per byte.');
  var b=[];for(var k=0;k<t.length;k+=2)b.push(parseInt(t.substr(k,2),16));
  var i=0,dur=8,vol=0x46,out=[];
  if(b[0]===0xE0)i=2;
  while(i<b.length){
    var x=b[i];
    if(x===0)break;
    if(x<0x80){dur=x;i++;if(i<b.length&&b[i]<0x80){vol=b[i];i++}continue}  /* volume 00 is a rest */
    if(x>=NOTE_LO&&x<=NOTE_HI){
      if(x<P_LO||x>P_HI)throw new Error('Pitch $'+hex2(x)+' at position '+(i+1)+' is outside the range the staff supports ($'+hex2(P_LO)+' to $'+hex2(P_HI)+').');
      out.push({p:x,dur:dur,vol:vol});i++;continue}
    if(x===0xE0){i+=2;continue}
    throw new Error('Byte '+hex2(x)+' at position '+(i+1)+' is a command this editor does not handle.');
  }
  return out;
}
/* ---- note values ----
   From the original tune (five 8-tick notes and a 96-tick note in a 17/16 bar), 8 ticks is a
   16th note, so a whole note is 128 ticks. The engine's longest length is 127, which is close
   enough to count as a whole note. */
var VALUES=[['Whole',128],['Half',64],['Quarter',32],['8th',16],['16th',8],['32nd',4],['64th',2],['128th',1]];
/* ticks -> {base, ticks (of the base), dots (0-2), exact, name}. A length that is not a plain,
   dotted or double-dotted value is "exact: false": it is drawn as the longest value that fits,
   and its name lists the values it would be tied from ("Quarter + 16th"). */
function noteValue(d){
  if(d===127)d=128;
  for(var i=0;i<VALUES.length;i++){
    var v=VALUES[i],b=v[1];
    if(d===b)return {base:v[0],ticks:b,dots:0,exact:true,name:v[0]};
    if(d*2===b*3)return {base:v[0],ticks:b,dots:1,exact:true,name:'Dotted '+lower(v[0])};
    if(d*4===b*7)return {base:v[0],ticks:b,dots:2,exact:true,name:'Double-dotted '+lower(v[0])};
  }
  var best=null;   /* the longest exact value that fits */
  VALUES.forEach(function(v){[[v[1],0],[v[1]*3/2,1],[v[1]*7/4,2]].forEach(function(c){
    if(c[0]<=d&&c[0]===Math.floor(c[0])&&(!best||c[0]>best.len))best={len:c[0],base:v[0],ticks:v[1],dots:c[1]}})});
  var parts=[],left=d;
  VALUES.forEach(function(v){while(left>=v[1]){parts.push(v[0]);left-=v[1]}});
  return {base:best.base,ticks:best.ticks,dots:best.dots,exact:false,name:parts.map(function(p,k){return k?lower(p):p}).join(' + ')};
}
function lower(n){return n.charAt(0).toLowerCase()+n.slice(1)}
/* does a tune of this many bytes keep the reverb? */
function hasReverb(len){return len<=REVERB_MAX_TUNE}
function compact(hex){return String(hex||'').replace(/\s+/g,'')}

/* ---- audio ---- */
var ctx=null,wave=null,live=[],timer=0,onEnd=null,held=false;
function ac(){if(!ctx){var C=window.AudioContext||window.webkitAudioContext;ctx=new C()}if(ctx.state==='suspended')ctx.resume();return ctx}
function voice(c,f,t0,dur,vol){
  if(vol<=0)return;   /* a rest */
  if(!wave)wave=c.createPeriodicWave(new Float32Array([0,1,.18,.07,.03]),new Float32Array(5));
  var o=c.createOscillator(),g=c.createGain(),l=c.createOscillator(),lg=c.createGain(),pk=.3*Math.min(1,vol/100);
  o.setPeriodicWave(wave);o.frequency.value=f;l.frequency.value=5.5;lg.gain.value=f*.004;
  g.gain.setValueAtTime(.0001,t0);g.gain.linearRampToValueAtTime(pk,t0+.02);
  g.gain.setValueAtTime(pk,Math.max(t0+.02,t0+dur-.04));g.gain.linearRampToValueAtTime(.0001,t0+dur);
  l.connect(lg);lg.connect(o.frequency);o.connect(g);g.connect(c.destination);
  o.start(t0);l.start(t0);o.stop(t0+dur+.03);l.stop(t0+dur+.03);live.push(o,l);
}
function freq(p){return 440*Math.pow(2,(midiOf(p)-69)/12)}
function stop(){
  held=false;
  live.forEach(function(o){try{o.stop()}catch(e){}});live=[];clearInterval(timer);timer=0;
  if(onEnd){var f=onEnd;onEnd=null;f()}
}
/* Play notes; onIndex(i) is called as each note starts and with -1 when playback ends. */
function play(notes,onIndex){
  stop();if(!notes.length)return;
  var c=ac(),t=c.currentTime+.05,sched=[],last=-2;
  notes.forEach(function(n){var d=n.dur*MS_TICK/1000;voice(c,freq(n.p),t,d,n.vol);sched.push([t,t+d]);t+=d});
  var end=t;
  onEnd=function(){if(onIndex)onIndex(-1)};
  timer=setInterval(function(){
    var now=c.currentTime,k=-1;
    if(now>end){stop();return}
    for(var i=0;i<sched.length;i++)if(now>=sched[i][0]&&now<sched[i][1])k=i;
    if(k>=0&&k!==last){last=k;if(onIndex)onIndex(k)}
  },30);
}
function preview(n){if(held)stop();try{var c=ac();voice(c,freq(n.p),c.currentTime+.01,Math.min(.4,n.dur*MS_TICK/1000),n.vol)}catch(e){}}
function playHex(hex,onIndex){play(parseHex(hex),onIndex)}
/* Pause and resume freeze the audio clock, so the notes and the timer carry on where they were. */

function playing(){return !!timer}
function paused(){return held&&!!timer}
function pause(){if(timer&&ctx&&!held){held=true;ctx.suspend()}}
function resume(){if(held){held=false;if(ctx)ctx.resume()}}

/* ---- files ---- */
function download(data,name){
  var blob=data instanceof Blob?data:new Blob([data],{type:'application/octet-stream'});
  var a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;
  document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(a.href)},4000);
}

window.FluteCore={BUDGET:BUDGET,ACT_BUDGET:ACT_BUDGET,ECHO_DELAY:ECHO_DELAY,FIRST_NOTE_MAX:FIRST_NOTE_MAX,MS_TICK_DEFAULT:MS_TICK_DEFAULT,msTick:msTick,REVERB_MAX_TUNE:REVERB_MAX_TUNE,P_LO:P_LO,P_HI:P_HI,hasReverb:hasReverb,noteValue:noteValue,
  hex2:hex2,midiOf:midiOf,nameOf:nameOf,encode:encode,parseHex:parseHex,compact:compact,play:play,playHex:playHex,stop:stop,preview:preview,
  pause:pause,resume:resume,playing:playing,paused:paused,
  download:download};
})();

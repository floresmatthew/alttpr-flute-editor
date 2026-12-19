/* Shared tune code: byte format and playback. Used by every page that plays a tune.
   (IPS patches come from the server: /tracks/<id>.ips) */
(function(){
var BUDGET=45, BASE=0xAB, ANCHOR=74 /* $AB = D5 */, HDR=[0xE0,0x0D], MS_TICK=12, TUNE_AT=0xD1750;
/* The game plays a reverb with the flute (SFX2 $3E): the same notes, quieter and 4 ticks later.
   It is built from the tune, never composed. services/tune.py builds the same bytes for IPS files.
   A tune of up to 21 bytes keeps it. A longer tune runs on into the reverb's 24 bytes (45 in all,
   0xD1750-0xD177C), and the flute's accompaniment byte at 0xD0C60 goes from $3E to $00 so the
   game stops playing it. */
var P_LO=0x91, P_HI=0xC0;   /* the pitches the staff supports: C3 to B6 */
var REVERB_AT=0xD1765, REVERB_BUDGET=24, REVERB_DELAY=[0x04,0x00,0xA8], REVERB_DROP=30, REVERB_MAX_TUNE=21;
var ACCOMP_AT=0xD0C60, ACCOMP_REVERB=0x3E, ACCOMP_NONE=0x00;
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
    if(x<=0xC7){
      if(x<P_LO||x>P_HI)throw new Error('Pitch $'+hex2(x)+' at position '+(i+1)+' is outside the range the staff supports ($91 to $C0).');
      out.push({p:x,dur:dur,vol:vol});i++;continue}
    if(x===0xE0){i+=2;continue}
    throw new Error('Byte '+hex2(x)+' at position '+(i+1)+' is a command this editor does not handle.');
  }
  return out;
}
/* 30 lower, but never below half (rounded up), so a rest stays silent and 1 stays 1 */
function reverbVolume(v){return Math.max(v-REVERB_DROP,Math.ceil(v/2))}
/* tune bytes -> reverb bytes: header, a silent 4-tick note, then the tune with every volume lowered */
function reverb(bytes){
  var out=bytes.slice(0,2).concat(REVERB_DELAY),body=bytes.slice(2),i=0;
  while(i<body.length){
    var x=body[i++];out.push(x);
    if(x>0&&x<0x80&&i<body.length-1&&body[i]<0x80)out.push(reverbVolume(body[i++]));
  }
  return out;
}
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

window.FluteCore={BUDGET:BUDGET,MS_TICK:MS_TICK,TUNE_AT:TUNE_AT,REVERB_AT:REVERB_AT,REVERB_BUDGET:REVERB_BUDGET,REVERB_MAX_TUNE:REVERB_MAX_TUNE,
  ACCOMP_AT:ACCOMP_AT,ACCOMP_REVERB:ACCOMP_REVERB,ACCOMP_NONE:ACCOMP_NONE,hasReverb:hasReverb,
  hex2:hex2,midiOf:midiOf,nameOf:nameOf,encode:encode,parseHex:parseHex,reverb:reverb,compact:compact,play:play,playHex:playHex,stop:stop,preview:preview,
  pause:pause,resume:resume,playing:playing,paused:paused,
  download:download};
})();

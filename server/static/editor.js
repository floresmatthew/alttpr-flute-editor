(function(){
var BUDGET=21, BASE=0xAB, HDR=[0xE0,0x0D];
var ORIGINAL="E0 0D 08 46 AB B0 B2 B7 B2 60 B4 08 3C AB B0 B2 B7 B2 60 B4 00";
var NAMES=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
var SEMI=[0,2,4,5,7,9,11];
var NAT={0:[0,0],1:[0,1],2:[1,0],3:[1,1],4:[2,0],5:[3,0],6:[3,1],7:[4,0],8:[4,1],9:[5,0],10:[5,1],11:[6,0]};
var YB=150, SMIN=21, SMAX=48, X0=96;
var $=function(id){return document.getElementById(id)};
var anchor=74 /* $AB = D5, fixed */, msTick=12, notes=[], sel=-1, brush={dur:8,vol:0x46}, xs=[], playIdx=-1;
var hex2=function(n){return (n<16?'0':'')+n.toString(16).toUpperCase()};
function midiOf(p){return anchor+(p-BASE)}
function nameOf(m){return NAMES[((m%12)+12)%12]+(Math.floor(m/12)-1)}
function stepOf(m){var pc=((m%12)+12)%12,oct=Math.floor(m/12)-1,n=NAT[pc];return {step:oct*7+n[0],sharp:n[1]}}
function midiOfStep(s){var o=Math.floor(s/7);return 12*(o+1)+SEMI[s-o*7]}
function yOf(s){return YB-(s-30)*5}
function stepAtY(y){return Math.max(SMIN,Math.min(SMAX,Math.round((YB-y)/5+30)))}
function pOfMidi(m){return BASE+(m-anchor)}
function validP(p){if(p<0x80||p>0xC7)return false;var s=stepOf(midiOf(p)).step;return s>=SMIN&&s<=SMAX}
function say(t,err){var m=$('msg');m.textContent=t||'';m.className=err?'err':''}

function encode(){
  var c=[],cd=null,cv=null;
  HDR.forEach(function(b,i){c.push({b:b,role:'hdr',n:-1,l:i?'$0D':'inst'})});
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
  var t=str.replace(/0x/gi,'').replace(/[^0-9a-fA-F]/g,'');
  if(!t.length)throw new Error('Nothing to load.');
  if(t.length%2)throw new Error('Use two hex digits per byte.');
  var b=[];for(var k=0;k<t.length;k+=2)b.push(parseInt(t.substr(k,2),16));
  var i=0,dur=8,vol=0x46,out=[];
  if(b[0]===0xE0)i=2;
  while(i<b.length){
    var x=b[i];
    if(x===0)break;
    if(x<0x80){dur=x;i++;if(i<b.length&&b[i]>0&&b[i]<0x80){vol=b[i];i++}continue}
    if(x<=0xC7){out.push({p:x,dur:dur,vol:vol});i++;continue}
    if(x===0xE0){i+=2;continue}
    throw new Error('Byte '+hex2(x)+' at position '+(i+1)+' is a command this editor does not handle.');
  }
  return out;
}

var CLEF='<g transform="translate(0,40)" style="stroke:var(--ink);stroke-width:1.8;fill:none;stroke-linecap:round"><path d="M30 58 L30 120 C30 127 22 127 22 122"/><path d="M30 60 C25 52 31 48 34 54 C36 60 31 68 22 80 C14 92 14 104 22 108 C31 112 36 102 31 97 C27 93 20 96 22 102"/></g>';
function render(){
  var cells=encode(), cost={};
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
    if(st<=28)for(var s=28;s>=st;s-=2)h+='<line x1="'+(cx-10)+'" x2="'+(cx+10)+'" y1="'+yOf(s)+'" y2="'+yOf(s)+'" style="stroke:var(--ink);stroke-width:.8"/>';
    if(st>=40)for(var s2=40;s2<=st;s2+=2)h+='<line x1="'+(cx-10)+'" x2="'+(cx+10)+'" y1="'+yOf(s2)+'" y2="'+yOf(s2)+'" style="stroke:var(--ink);stroke-width:.8"/>';
    if(on)h+='<rect x="'+(cx-18)+'" y="'+(cy-14)+'" width="36" height="28" rx="6" style="fill:var(--pitch);opacity:.12"/>';
    if(si.sharp)h+='<text x="'+(cx-17)+'" y="'+(cy+5)+'" style="font:15px var(--sans);fill:'+col+'">&#9839;</text>';
    var open=n.dur>=48;
    h+='<ellipse cx="'+cx+'" cy="'+cy+'" rx="6.5" ry="4.6" transform="rotate(-20 '+cx+' '+cy+')" style="fill:'+(open?'var(--surface)':col)+';stroke:'+col+';stroke-width:1.6"/>';
    var up=st<34;
    h+='<line x1="'+(up?cx+6:cx-6)+'" x2="'+(up?cx+6:cx-6)+'" y1="'+cy+'" y2="'+(up?cy-30:cy+30)+'" style="stroke:'+col+';stroke-width:1.3"/>';
    h+='<rect x="'+(cx-10)+'" y="205" width="'+(gaps[i]-8)+'" height="5" rx="2" style="fill:'+(on?'var(--len)':'var(--line)')+'"/>';
    var tc=bad?'var(--bad)':(on?'var(--pitch)':'var(--ink)');
    h+='<text x="'+cx+'" y="226" text-anchor="middle" style="font:500 12px var(--mono);fill:'+tc+'">'+nameOf(m)+'</text>';
    h+='<text x="'+cx+'" y="240" text-anchor="middle" style="font:12px var(--mono);fill:var(--len)">'+n.dur+'</text>';
    h+='<text x="'+cx+'" y="254" text-anchor="middle" style="font:12px var(--mono);fill:var(--vol)">$'+hex2(n.vol)+'</text>';
    h+='<text x="'+cx+'" y="268" text-anchor="middle" style="font:12px var(--mono);fill:var(--muted)">'+cost[i]+'</text>';
  });
  h+='<line x1="'+(x+8)+'" x2="'+(x+8)+'" y1="'+(YB-40)+'" y2="'+YB+'" style="stroke:var(--ink);stroke-width:1.2"/><line x1="'+(x+12)+'" x2="'+(x+12)+'" y1="'+(YB-40)+'" y2="'+YB+'" style="stroke:var(--ink);stroke-width:3"/>';
  if(!notes.length)h+='<text x="'+X0+'" y="'+(YB-15)+'" style="font:14px var(--sans);fill:var(--muted)">Click the staff to add a note.</text>';
  var s=$('staff');s.setAttribute('width',W);s.setAttribute('height',282);s.setAttribute('viewBox','0 0 '+W+' 282');s.innerHTML=h;
  // hex bar
  var total=cells.length, over=total>BUDGET, ch='';
  cells.forEach(function(c,i){
    var cls='cell '+c.role+(c.n===sel&&c.n>=0?' sel':'')+(i>=BUDGET?' over':'');
    ch+='<div class="'+cls+'" title="'+c.role+'"><b>'+hex2(c.b)+'</b><i>'+c.l+'</i></div>';
  });
  for(var f=total;f<BUDGET;f++)ch+='<div class="cell free"><b>--</b><i>free</i></div>';
  $('cells').innerHTML=ch;
  $('used').textContent=total;
  $('used').className=over?'over':'';
  $('free').innerHTML=over?'<span class="over">'+(total-BUDGET)+' over. Shorten the tune or reuse one length and volume.</span>':'<span>'+(BUDGET-total)+' free</span>';
  $('hex').value=cells.map(function(c){return hex2(c.b)}).join(' ');
  var secs=notes.reduce(function(a,n){return a+n.dur},0)*msTick/1000;
  $('total').textContent=notes.length+' notes, about '+secs.toFixed(1)+' s';
  syncControls();
}
function syncControls(){
  var n=sel>=0?notes[sel]:null;
  $('selname').textContent=n?nameOf(midiOf(n.p))+'  $'+hex2(n.p):'No note';
  var d=n?n.dur:brush.dur, v=n?n.vol:brush.vol;
  if(document.activeElement!==$('dur'))$('dur').value=d;
  if(document.activeElement!==$('vol'))$('vol').value=v;
  ['semiDn','semiUp','octDn','octUp','del'].forEach(function(id){$(id).disabled=!n});
  Array.prototype.forEach.call($('chips').children,function(b){b.setAttribute('aria-pressed',String(+b.textContent===d))});
  Array.prototype.forEach.call($('vchips').children,function(b){b.setAttribute('aria-pressed',String(+b.dataset.v===v))});
}

var ctx=null,wave=null,live=[],timer=0;
function ac(){if(!ctx){var C=window.AudioContext||window.webkitAudioContext;ctx=new C()}if(ctx.state==='suspended')ctx.resume();return ctx}
function voice(c,f,t0,dur,vol){
  if(!wave)wave=c.createPeriodicWave(new Float32Array([0,1,.18,.07,.03]),new Float32Array(5));
  var o=c.createOscillator(),g=c.createGain(),l=c.createOscillator(),lg=c.createGain(),pk=.3*Math.min(1,vol/100);
  o.setPeriodicWave(wave);o.frequency.value=f;l.frequency.value=5.5;lg.gain.value=f*.004;
  g.gain.setValueAtTime(.0001,t0);g.gain.linearRampToValueAtTime(pk,t0+.02);
  g.gain.setValueAtTime(pk,Math.max(t0+.02,t0+dur-.04));g.gain.linearRampToValueAtTime(.0001,t0+dur);
  l.connect(lg);lg.connect(o.frequency);o.connect(g);g.connect(c.destination);
  o.start(t0);l.start(t0);o.stop(t0+dur+.03);l.stop(t0+dur+.03);live.push(o,l);
}
function freq(p){return 440*Math.pow(2,(midiOf(p)-69)/12)}
function preview(i){try{var c=ac(),n=notes[i];voice(c,freq(n.p),c.currentTime+.01,Math.min(.4,n.dur*msTick/1000),n.vol)}catch(e){}}
function stopAll(){live.forEach(function(o){try{o.stop()}catch(e){}});live=[];clearInterval(timer);if(playIdx!==-1){playIdx=-1;render()}}
function playAll(){
  stopAll();if(!notes.length)return;
  try{
    var c=ac(),t=c.currentTime+.05,sched=[];
    notes.forEach(function(n,i){var d=n.dur*msTick/1000;voice(c,freq(n.p),t,d,n.vol);sched.push([t,t+d]);t+=d});
    var end=t;
    timer=setInterval(function(){
      var now=c.currentTime,k=-1;
      for(var i=0;i<sched.length;i++)if(now>=sched[i][0]&&now<sched[i][1])k=i;
      if(now>end){stopAll();return}
      if(k!==playIdx){playIdx=k;render()}
    },30);
  }catch(e){say('Audio could not start in this browser.',true)}
}

function pos(e){var r=$('staff').getBoundingClientRect();return {x:e.clientX-r.left,y:e.clientY-r.top}}
var dragging=false,lastStep=null;
function hit(x,y){
  for(var i=0;i<notes.length;i++){
    var si=stepOf(midiOf(notes[i].p)),st=Math.max(SMIN,Math.min(SMAX,si.step));
    if(Math.abs(x-xs[i])<=16&&Math.abs(y-yOf(st))<=11)return i;
    if(y>=200&&Math.abs(x-xs[i])<=16)return i;
  }
  return -1;
}
function setPitchFromStep(st){
  var p=pOfMidi(midiOfStep(st));
  if(!validP(p)){say('That pitch is outside the range the engine can play ($80 to $C7).',true);return false}
  notes[sel].p=p;return true;
}
function act(q){
  if(q.x<X0-20&&hit(q.x,q.y)<0)return false;
  say('');
  var i=hit(q.x,q.y);
  if(i>=0){sel=i;dragging=q.y<200;lastStep=null;render();preview(i)}
  else if(q.y<198){
    var st=stepAtY(q.y),p=pOfMidi(midiOfStep(st));
    if(!validP(p)){say('That pitch is outside the range the engine can play ($80 to $C7).',true);return false}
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
      if(tp.i>=0&&tp.i===sel&&tp.y<200&&dy>dx*1.5){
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

function edit(fn){if(sel<0)return;fn(notes[sel]);render()}
function shift(d){
  if(sel<0)return;var p=notes[sel].p+d;
  if(!validP(p)){say('That pitch is outside the range the engine can play ($80 to $C7).',true);return}
  say('');notes[sel].p=p;render();preview(sel);
}
function clampInt(v,lo,hi,dflt){v=parseInt(v,10);return isNaN(v)?dflt:Math.max(lo,Math.min(hi,v))}
$('semiUp').onclick=function(){shift(1)};$('semiDn').onclick=function(){shift(-1)};
$('octUp').onclick=function(){shift(12)};$('octDn').onclick=function(){shift(-12)};
$('del').onclick=function(){if(sel<0)return;notes.splice(sel,1);sel=Math.min(sel,notes.length-1);render()};
$('dur').oninput=function(){var v=clampInt(this.value,1,127,brush.dur);brush.dur=v;edit(function(n){n.dur=v})};
$('vol').oninput=function(){var v=clampInt(this.value,1,127,brush.vol);brush.vol=v;edit(function(n){n.vol=v})};
$('dur').onblur=$('vol').onblur=syncControls;
var REST_MSG='Rest: volume 1 is almost silent. Changing volume costs 3 bytes, and so does changing back, so a rest in the middle of a tune uses about 6 bytes.';
[1,40,70,100].forEach(function(v){var b=document.createElement('button');b.type='button';b.className='chip';b.textContent=v===1?'1 (Rest)':v;b.dataset.v=v;b.setAttribute('aria-pressed','false');
  if(v===1)b.title=REST_MSG;
  b.onclick=function(){brush.vol=v;if(sel>=0)notes[sel].vol=v;render();if(v===1)say(REST_MSG)};$('vchips').appendChild(b)});
[4,8,16,24,32,48,96].forEach(function(v){var b=document.createElement('button');b.type='button';b.className='chip';b.textContent=v;b.setAttribute('aria-pressed','false');
  b.onclick=function(){brush.dur=v;if(sel>=0)notes[sel].dur=v;render()};$('chips').appendChild(b)});
$('play').onclick=playAll;$('stop').onclick=stopAll;
$('copy').onclick=function(){
  var t=$('hex').value;
  try{navigator.clipboard.writeText(t).then(function(){say('Copied '+t.split(' ').length+' bytes.')},function(){$('hex').select();say('Select the text and copy it.')})}
  catch(e){$('hex').select();say('Select the text and copy it.')}
};
$('hex').onclick=function(){this.select()};
function shareUrl(){return location.origin+location.pathname+'?t='+$('hex').value.replace(/\s+/g,'')}
$('share').onclick=function(){
  if(encode().length>BUDGET){say('That tune is over the 21-byte limit, so it cannot be shared yet.',true);return}
  var u=shareUrl();
  try{navigator.clipboard.writeText(u).then(function(){say('Link copied. Anyone who opens it gets this tune on the staff.')},function(){prompt('Copy this link:',u)})}
  catch(e){prompt('Copy this link:',u)}
};
function load(s){try{notes=parseHex(s);sel=-1;say('Loaded '+notes.length+' notes.');render()}catch(e){say(e.message,true)}}
$('load').onclick=function(){load($('loadin').value)};
$('clearin').onclick=function(){$('loadin').value='';$('loadin').focus()};
$('reset').onclick=function(){load(ORIGINAL);$('loadin').value=''};
document.addEventListener('keydown',function(e){
  var t=e.target.tagName;if(t==='INPUT'||t==='TEXTAREA'||t==='SELECT'||t==='BUTTON')return;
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

var TUNE_AT=0xD1750,PTR_AT=0xD0BF4;
function patchRom(buf,name){
  var data=$('hex').value.split(/\s+/).map(function(h){return parseInt(h,16)});
  if(encode().length>BUDGET){throw new Error('That tune is over the 21-byte limit, so it would spill into other data.')}
  var rom=new Uint8Array(buf),size=rom.length,h=size%1024;
  if(h!==0&&h!==512)throw new Error('That file does not look like a SNES ROM (its size is not a whole number of 1 KB blocks, with or without a 512-byte header).');
  if(size>16*1024*1024)throw new Error('That file is too large to be an A Link to the Past ROM.');
  if(size-h<0x100000)throw new Error('That ROM is smaller than 1 MB, so it is not A Link to the Past.');
  if(rom[PTR_AT+h]!==0xA0||rom[PTR_AT+h+1]!==0x23)throw new Error('This ROM does not have the flute sound where expected (the pointer at 0x'+(PTR_AT+h).toString(16).toUpperCase()+' should be A0 23). It may be a different version or region, so nothing was patched.');
  var off=TUNE_AT+h;
  for(var i=0;i<data.length;i++)rom[off+i]=data[i];
  var sum='';
  var n=size-h;
  if(n>=0x80000&&(n&(n-1))===0){
    var c=0x7FDC+h,old=rom[c]|(rom[c+1]<<8),oc=rom[c+2]|(rom[c+3]<<8);
    if(((old^oc)&0xFFFF)===0xFFFF){
      rom[c]=0xFF;rom[c+1]=0xFF;rom[c+2]=0;rom[c+3]=0;
      var t=0;for(var j=h;j<size;j++)t+=rom[j];
      t&=0xFFFF;var cm=t^0xFFFF;
      rom[c]=cm&255;rom[c+1]=cm>>8;rom[c+2]=t&255;rom[c+3]=t>>8;
      sum=' The internal checksum was updated.';
    }
  }
  var m=/^(.*?)(\.[A-Za-z0-9]+)?$/.exec(name||'rom.sfc'),base=(m[1]||'rom').replace(/[^\p{L}\p{N} ._-]/gu,'').trim()||'rom',ext=m[2]||'.sfc';
  return {blob:new Blob([rom],{type:'application/octet-stream'}),name:base+'-flute'+ext,
    msg:'Patched '+data.length+' bytes at 0x'+off.toString(16).toUpperCase()+(h?' (header detected)':'')+'.'+sum+' Saved as a new file.'};
}
$('patch').onclick=function(){$('romfile').click()};
$('romfile').onchange=function(){
  var f=this.files&&this.files[0];this.value='';
  if(!f)return;
  var r=new FileReader();
  r.onerror=function(){say('Could not read that file.',true)};
  r.onload=function(){
    try{
      var out=patchRom(r.result,f.name);
      var a=document.createElement('a');a.href=URL.createObjectURL(out.blob);a.download=out.name;
      document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(a.href)},4000);
      say(out.msg+' Test it in an emulator before you use it.');
    }catch(e){say(e.message,true)}
  };
  r.readAsArrayBuffer(f);
};
window.Flute={
  load:load,
  hex:function(){return $('hex').value},
  say:say,
  overBudget:function(){return encode().length>BUDGET},
  showStaff:function(){$('staff').scrollIntoView({behavior:'smooth',block:'center'})}
};
$('morebtn').onclick=function(){var bar=document.querySelector('.hexbar'),o=bar.classList.toggle('open');this.setAttribute('aria-expanded',String(o));this.textContent=o?'Hide bytes':'Bytes and patch'};
(function(){
  var t=null;try{t=new URLSearchParams(location.search).get('t')}catch(e){}
  if(t&&/^[0-9a-fA-F]{2,64}$/.test(t)&&t.length%2===0){
    var h=t.match(/../g).join(' ').toUpperCase();
    try{var ns=parseHex(h);if(!ns.length)throw new Error('it has no notes');notes=ns;sel=-1;render();$('loadin').value=h;say('Loaded a shared tune with '+ns.length+' notes.');return}
    catch(e){load(ORIGINAL);say('The shared link has a tune that could not be read, so the original was loaded. ('+e.message+')',true);return}
  }
  load(ORIGINAL);say('');
})();
})();

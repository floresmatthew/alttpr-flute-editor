/* Editor page, on top of editor.js. As the staffs change it asks the server what the library
   knows about them (/api/tracks/lookup), and from that it:
   - fills the one-line header: the title (typed in for a new tune, plain text for one already
     submitted), its author or a badge, and Submit (its label says what it sends), Edit, or
     Cancel and Save while editing;
   - writes each part's status line in the tabs above the staff, or its stars;
   - points IPS patch at the server's download, and runs Edit (change a tune in place).
   It also loads sidebar tunes without a page reload. */
(function(){
var C=window.FluteCore, F=window.Flute, $=function(id){return document.getElementById(id)};
var head=$('tuneHead');
var canSubmit=head.getAttribute('data-can-submit')==='1';
var meId=+head.getAttribute('data-me')||null;   /* who is signed in, from the page itself */
var lastKey=null, timer=0, reqId=0;
var look=null;       /* the last lookup: what the library knows about the tunes on the staffs */
var typedTitle='';   /* what the person typed in the title box, kept while the box shows another tune's title */
var editing=null;    /* while editing: {travel, activation, thex, ahex, title} as they were when Edit was pressed */
var editWhy='';      /* why Save is greyed, said once when it changes */
/* /?t=…&a=…&edit=1 (the library's Edit) starts editing once the tunes are looked up, if this person may. */
var wantEdit=false;try{wantEdit=new URLSearchParams(location.search).get('edit')==='1'}catch(e){}
function dropEditFlag(){
  wantEdit=false;
  try{var u=new URL(location.href);u.searchParams.delete('edit');history.replaceState(history.state,'',u)}catch(e){}
}
function get(u){return fetch(u,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error('Request failed');return r.json()})}
function send(method,url,body){
  return fetch(url,{method:method,credentials:'same-origin',headers:{'Content-Type':'application/json','X-Requested-With':'fetch'},body:JSON.stringify(body)})
    .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Saving failed.');return j})});
}
function mine(t){return !!(t&&meId!==null&&t.author_id===meId)}
function key(st){return st.travel.hex+'|'+(st.activation.n?st.activation.hex:'')}

/* ---- what the staffs hold, as far as the library is concerned ---- */
function mode(){
  if(!look)return 'new';
  var song=F.state().activation.n>0;   /* the box shows a set only when both staffs hold it */
  if(look.set&&!!look.set.activation===song)return 'library';
  if(look.pending&&!!look.pending.activation===song)return 'pending';
  return 'new';
}
/* The Submit button: {label, ok, travelId (adding a weathervane tune to your own travel tune),
   title (that tune's title, fixed)}. Each person's tunes are their own: a weathervane tune is
   submitted with a new travel tune, or added to one of your own that has none. */
function plan(st){
  if(!canSubmit)return {label:'Submit for review',ok:false};
  if(!st.travel.n)return {label:'Add notes to the travel tune',ok:false};
  /* Too long: the button greys out but keeps its label; the byte count above the staff says what is wrong. */
  var ok=!(st.travel.problem||st.activation.problem);
  var L=look||{},song=st.activation.n>0;
  if(song&&L.mine)return {label:'Submit weathervane tune',ok:ok,travelId:L.mine.travel.id,title:L.mine.travel.title};
  return {label:song?'Submit both':'Submit travel tune',ok:ok};
}

/* Each tab's status line, or its stars once that part is in the library. */
function status(p,st){
  var s=st[p],L=look||{},el=$('pstat-'+p),stars=$('prate-'+p),rated=null;
  var txt=(function(){
    if(!s.n)return p==='travel'?'Empty: add some notes':'None yet';
    var m=mode(),t=m==='library'?L.set[p]:m==='pending'?L.pending[p]:(p==='travel'&&L.mine?L.mine.travel:null);
    if(t){if(t.status==='approved'){rated=t;return ''}return t.status==='rejected'?'Not accepted':'Waiting for review'}
    return 'New · '+s.bytes+' of '+s.budget+' bytes';
  })();
  el.textContent=txt;el.className='pstat';
  var key=rated?rated.id+':'+rated.my_rating+':'+rated.ratings:'';
  if(stars.getAttribute('data-for')!==key){
    stars.textContent='';stars.setAttribute('data-for',key);
    if(rated&&window.FluteStars)stars.appendChild(FluteStars.build(rated));
  }
}
/* After rating, keep the lookup's copy in step, so a repaint shows the new stars. */
document.addEventListener('flute:rated',function(e){
  var t=e.detail,L=look||{};
  [L.set,L.pending,L.mine].forEach(function(x){if(x)['travel','activation'].forEach(function(k){if(x[k]&&x[k].id===t.id)x[k]=t})});
  ['travel','activation'].forEach(function(k){var b=$('prate-'+k);if(b.querySelector('[data-track="'+t.id+'"]'))b.setAttribute('data-for',t.id+':'+t.my_rating+':'+t.ratings)});
});
function byLine(t){
  var by=document.createElement('span');by.textContent='by ';
  if(t.author_username){var a=document.createElement('a');a.href='/user/'+t.author_username;a.textContent=t.author;by.appendChild(a)}
  else by.appendChild(document.createTextNode(t.author));
  return by;
}
function badge(text,cls){var b=document.createElement('span');b.className='badge '+cls;b.textContent=text;return b}
/* The title: an input that is plain text (read-only) unless it may be typed in. */
function setTitle(text,editable){
  var title=$('title');
  if(editable){if(title.readOnly){title.readOnly=false;title.value=text}}
  else{if(!title.readOnly)typedTitle=title.value;title.readOnly=true;title.value=text}
}
function paint(){
  var st=F.state(),m=editing?'editing':mode(),L=look||{};
  status('travel',st);status('activation',st);
  head.setAttribute('data-mode',m);
  var meta=$('tuneMeta');meta.textContent='';
  $('editCancel').hidden=$('editSave').hidden=m!=='editing';
  if(editing){$('submit').hidden=true;$('editBtn').hidden=true;syncEdit();return}
  $('submit').hidden=m!=='new';
  var ips=$('ips');$('ipsKey').hidden=m!=='library';   /* Save IPS, on the deck */
  var parts=m==='library'?L.set:m==='pending'?L.pending:null;
  var ed=parts&&((parts.travel&&parts.travel.edit)||(parts.activation&&parts.activation.edit));
  $('editBtn').hidden=!ed;
  if(ed)$('editBtn').textContent=meId!==null&&!mine(parts.travel)&&!mine(parts.activation)?'Edit as admin':'Edit';
  if(m==='new'){paintSubmit(st);return}
  setTitle(parts.title,false);
  meta.appendChild(byLine(parts.travel));
  if(m==='library'){
    ips.href='/tracks/'+L.set.travel.id+'.ips';
    $('ipsTip').textContent='Save IPS: download an .ips patch (unheadered US ROM)'+(L.set.activation?' of the travel tune and weathervane tune':'');
    return;
  }
  var rejected=L.pending.status==='rejected';
  meta.appendChild(badge(rejected?'not accepted':'pending',rejected?'rejected':'pending'));
}
function paintSubmit(st){
  var p=plan(st),btn=$('submit');
  btn.textContent=p.label;btn.disabled=!p.ok;
  if(p.title)setTitle(p.title,false);else setTitle(typedTitle,true);
  head.plan=p;
}

function lookup(st){
  var id=++reqId,q='hex='+encodeURIComponent(C.compact(st.travel.hex));
  if(st.activation.n&&!st.activation.problem)q+='&activation='+encodeURIComponent(C.compact(st.activation.hex));
  get('/api/tracks/lookup?'+q).then(function(j){
    if(id!==reqId)return;
    look=j;paint();
    if(wantEdit){var parts=j.set||j.pending,go=parts&&((parts.travel&&parts.travel.edit)||(parts.activation&&parts.activation.edit));dropEditFlag();if(go)startEdit()}
  },function(){if(id===reqId){look=null;paint()}});
}
F.onChange(function(st){
  if(editing){paint();return}   /* while editing, the staffs belong to the tune being edited */
  var k=key(st);
  if(k===lastKey){paint();return}
  lastKey=k;look=null;clearTimeout(timer);
  if(!st.travel.n||st.travel.problem){reqId++;paint();return}
  paint();
  timer=setTimeout(function(){lookup(st)},250);
});

$('title').addEventListener('input',function(){if(editing)paint();else if(!this.readOnly)typedTitle=this.value});
head.addEventListener('submit',function(e){
  if(editing){e.preventDefault();save();return}   /* Enter in the title while editing saves */
  var p=this.plan,st=F.state();
  if(!p||!p.ok){e.preventDefault();return}
  $('submitHex').value=st.travel.hex;
  $('submitAct').value=st.activation.n?st.activation.hex:'';
  $('submitTravelId').value=p.travelId||'';
});

/* ---- editing a tune in place ---- */
function changed(st){
  return st.travel.hex!==editing.thex||(st.activation.n?st.activation.hex:'')!==editing.ahex||$('title').value.trim()!==editing.title;
}
function syncEdit(){
  var st=F.state(),bad=st.travel.problem||st.activation.problem;
  var lostSong=editing.activation&&!st.activation.n;
  var why=!st.travel.n?'Add some notes to the travel tune first.'
    :lostSong?'A weathervane tune needs notes. To remove it, delete it from the library.':'';
  var save=$('editSave');
  save.disabled=!!why||!!bad||!changed(st)||!$('title').value.trim();
  save.title=why;
  if(why&&why!==editWhy)F.say(why,true);
  editWhy=why;
  var meta=$('tuneMeta');meta.textContent='';
  meta.appendChild(badge('editing','pending'));
  if(!(mine(editing.travel)||mine(editing.activation)))meta.appendChild(byLine(editing.travel));
}
function startEdit(){
  var parts=look&&(look.set||look.pending);
  if(!parts)return;
  var t=parts.travel,a=parts.activation||null;
  if(!(t.edit||(a&&a.edit)))return;
  clearTimeout(timer);reqId++;   /* a lookup still on its way must not change the header back */
  var st=F.state();
  editing={travel:t,activation:a,thex:st.travel.hex,ahex:st.activation.n?st.activation.hex:'',title:t.title};
  editWhy='';
  /* what may change: the parts this person may edit, and a new song for their own tune */
  F.lock('travel',!t.edit);
  F.lock('activation',a?!a.edit:!mine(t));
  var title=$('title');title.readOnly=!t.edit;title.value=t.title;
  paint();if(t.edit)title.focus();
}
function stopEdit(restore){
  var e=editing;editing=null;lastKey=null;$('title').readOnly=true;   /* so the edited title is not kept as typed text */
  F.lock('travel',false);F.lock('activation',false);F.say('');
  if(restore){F.loadPart('activation',e.ahex);F.loadPart('travel',e.thex)}
  else{var st=F.state();lastKey=key(st);look=null;paint();lookup(st)}
}
function save(){
  if($('editSave').disabled)return;
  var st=F.state(),ed=editing,steps=[];
  var title=$('title').value,ahex=st.activation.n?st.activation.hex:'';
  if(ed.travel.edit&&(st.travel.hex!==ed.thex||title.trim()!==ed.title))
    steps.push(function(){return send('PATCH','/api/tracks/'+ed.travel.id,{title:title,hex:st.travel.hex})});
  if(ed.activation&&ed.activation.edit&&ahex!==ed.ahex)
    steps.push(function(){return send('PATCH','/api/tracks/'+ed.activation.id,{title:title,hex:ahex})});
  if(!ed.activation&&ahex)
    steps.push(function(){return send('POST','/api/tracks',{travel_id:ed.travel.id,activation:ahex})});
  $('editSave').disabled=true;
  steps.reduce(function(p,f){return p.then(f)},Promise.resolve()).then(function(){
    history.replaceState(null,'','/'+F.query());
    stopEdit(false);
  },function(err){F.say(err.message,true);$('editSave').disabled=false});
}
$('editBtn').onclick=startEdit;
$('editCancel').onclick=function(){stopEdit(true)};
$('editSave').onclick=save;

/* Sidebar titles are links to /?t=…&a=…; with the editor running, load them in place instead. */
Array.prototype.forEach.call(document.querySelectorAll('[data-load-hex]'),function(a){
  a.addEventListener('click',function(e){
    if(e.ctrlKey||e.metaKey||e.shiftKey||e.button!==0)return;
    e.preventDefault();
    if(editing){
      if(!confirm('Stop editing "'+editing.travel.title+'"? Changes you have not saved are lost.'))return;
      editing=null;F.lock('travel',false);F.lock('activation',false);
    }
    F.loadPart('activation',a.getAttribute('data-load-act')||'');
    if(F.loadPart('travel',a.getAttribute('data-load-hex'))){
      F.setPart('travel');history.replaceState(null,'',a.getAttribute('href'));F.showStaff();
    }
  });
});
})();

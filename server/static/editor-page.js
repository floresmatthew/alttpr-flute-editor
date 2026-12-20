/* Editor page, on top of editor.js: picks between the "Create a tune" box and the library bar
   as the staff changes (asks the server's /api/tracks/lookup), fills the submit form's hex,
   points IPS patch at the server's download, shows the
   tune's stars (rate it right here), and loads sidebar tunes without a page reload. */
(function(){
var C=window.FluteCore, F=window.Flute, $=function(id){return document.getElementById(id)};
var canSubmit=$('shareBox').getAttribute('data-can-submit')==='1';
var meId=+$('shareBox').getAttribute('data-me')||null;   /* who is signed in, from the page itself */
var lastHex=null, timer=0, reqId=0;
var current=null;   /* the library or submitted tune now on the staff, when it is one */
var editing=null;   /* while editing: {track, hex, title} as they were when Edit was pressed */
var EDIT_HINT=$('editHint').textContent;
/* /?t=<hex>&edit=1 (the library's Edit) starts editing once the tune is looked up, if this person may. */
var wantEdit=false;try{wantEdit=new URLSearchParams(location.search).get('edit')==='1'}catch(e){}
function dropEditFlag(){
  wantEdit=false;
  try{var u=new URL(location.href);u.searchParams.delete('edit');history.replaceState(history.state,'',u)}catch(e){}
}

function get(u){return fetch(u,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error('Request failed');return r.json()})}

function show(state,info){
  current=state==='new'?null:info.track;
  $('editBox').hidden=true;
  $('shareBox').hidden=state!=='new';
  $('libBox').hidden=state==='new';
  $('editBtn').hidden=!(current&&current.edit);
  if(current&&current.edit)$('editBtn').textContent=meId!==null&&current.author_id!==meId?'Edit as admin':'Edit';
  var ips=$('ips');ips.hidden=state!=='approved';
  if(state==='new'){
    var n=F.noteCount(),over=F.overBudget();
    $('submit').disabled=!canSubmit||!n||over;
    if(canSubmit){
      var hint=$('submitHint');
      hint.textContent=!n?'Add some notes to the staff first.':over?'This tune is over the '+C.BUDGET+'-byte limit. Shorten it before you submit.':'';
      hint.hidden=!hint.textContent;
    }
    return;
  }
  var t=info.track;
  if(state==='approved'){
    $('libEyebrow').hidden=true;
    $('libTitle').textContent=t.title;
    $('libMeta').textContent='by '+t.author;
    var box=$('libRating');box.textContent='';box.hidden=false;
    if(window.FluteStars)box.appendChild(FluteStars.build(t));
    $('libHint').hidden=true;
    ips.href='/tracks/'+t.id+'.ips';
    return;
  }
  var mine=t&&info.mine;
  $('libEyebrow').hidden=false;$('libHint').hidden=false;
  $('libEyebrow').textContent=info.status==='rejected'?'Not accepted':'Waiting for review';
  $('libTitle').textContent=t?t.title:'This exact tune has already been submitted';
  $('libMeta').textContent=t?'by '+t.author:'';
  $('libRating').hidden=true;
  $('libHint').textContent=info.status==='rejected'
    ?(mine?'A moderator turned this tune down. Change it to submit a new version.':'A moderator turned this tune down.')
    :(mine?'You submitted this tune. It shows in the library once a moderator approves it.':'Someone has submitted this tune and it is waiting for review. Change any note to make it your own.');
}


function lookup(hex){
  var id=++reqId;
  get('/api/tracks/lookup?hex='+encodeURIComponent(C.compact(hex))).then(function(j){
    if(id!==reqId)return;
    if(!j.submitted)show('new');
    else{j.mine=!!(j.track&&meId!==null&&j.track.author_id===meId);show(j.status==='approved'?'approved':'submitted',j)}
    if(wantEdit){var go=current&&current.edit;dropEditFlag();if(go)startEdit()}
  },function(){if(id===reqId)show('new')});
}
F.onChange(function(hex,over,n){
  if(editing){syncEdit();return}   /* while editing, the staff belongs to the tune being edited */
  if(hex===lastHex){if(!$('shareBox').hidden)show('new');return}
  lastHex=hex;clearTimeout(timer);
  if(over||!n){reqId++;show('new');return}
  timer=setTimeout(function(){lookup(hex)},250);
});

$('shareBox').addEventListener('submit',function(e){
  if(!F.noteCount()||F.overBudget()){e.preventDefault();return}
  $('submitHex').value=F.hex();
});

/* ---- editing a tune in place ---- */
function syncEdit(){
  var n=F.noteCount(),over=F.overBudget(),hint=$('editHint');
  var changed=F.hex()!==editing.hex||$('editTitle').value.trim()!==editing.title;
  $('editSave').disabled=!n||over||!changed||!$('editTitle').value.trim();
  hint.className='hint';
  hint.textContent=!n?'Add some notes to the staff first.':over?'This tune is over the '+C.BUDGET+'-byte limit. Shorten it before you save.':EDIT_HINT;
}
function startEdit(){
  if(!current||!current.edit)return;
  clearTimeout(timer);reqId++;   /* a lookup still on its way must not swap the boxes back */
  editing={track:current,hex:F.hex(),title:current.title};
  var mine=meId!==null&&current.author_id===meId;
  $('editH').textContent=mine?'Editing your tune':'Editing '+current.author+'\u2019s tune';
  $('editTitle').value=current.title;
  $('libBox').hidden=true;$('shareBox').hidden=true;$('editBox').hidden=false;
  syncEdit();$('editTitle').focus();
}
function stopEdit(hex){
  editing=null;$('editBox').hidden=true;lastHex=null;
  if(hex&&F.hex()!==hex)F.load(hex);   /* the staff's onChange then looks the tune up again */
  else{lastHex=F.hex();lookup(F.hex())}
}
$('editBtn').onclick=startEdit;
$('editTitle').oninput=syncEdit;
$('editCancel').onclick=function(){stopEdit(editing.hex)};
$('editBox').addEventListener('submit',function(e){
  e.preventDefault();
  if($('editSave').disabled)return;
  var id=editing.track.id,hint=$('editHint');
  $('editSave').disabled=true;
  fetch('/api/tracks/'+id,{method:'PATCH',credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-Requested-With':'fetch'},
    body:JSON.stringify({title:$('editTitle').value,hex:F.hex()})
  }).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Saving failed.');return j})})
  .then(function(t){
    history.replaceState(null,'','/?t='+t.compact);
    stopEdit();
  },function(err){hint.textContent=err.message;hint.className='hint err';$('editSave').disabled=false});
});

/* Sidebar titles are links to /?t=…; with the editor running, load them in place instead. */
Array.prototype.forEach.call(document.querySelectorAll('[data-load-hex]'),function(a){
  a.addEventListener('click',function(e){
    if(e.ctrlKey||e.metaKey||e.shiftKey||e.button!==0)return;
    e.preventDefault();
    if(editing){
      if(!confirm('Stop editing "'+editing.track.title+'"? Changes you have not saved are lost.'))return;
      editing=null;$('editBox').hidden=true;lastHex=null;
    }
    if(F.load(a.getAttribute('data-load-hex'))){
      history.replaceState(null,'',a.getAttribute('href'));F.showStaff();
    }
  });
});
})();

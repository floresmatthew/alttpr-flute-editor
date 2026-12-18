/* Editor page, on top of editor.js: picks between the "Create a tune" box and the library bar
   as the staff changes (asks the server's /api/tracks/lookup), fills the submit form's hex,
   points IPS patch at the server's download, shows the
   tune's stars (rate it right here), and loads sidebar tunes without a page reload. */
(function(){
var C=window.FluteCore, F=window.Flute, $=function(id){return document.getElementById(id)};
var canSubmit=$('shareBox').getAttribute('data-can-submit')==='1';
var lastHex=null, timer=0, reqId=0;

function get(u){return fetch(u,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error('Request failed');return r.json()})}

function show(state,info){
  $('shareBox').hidden=state!=='new';
  $('libBox').hidden=state==='new';
  var ips=$('ips');ips.hidden=state!=='approved';
  if(state==='new'){
    var n=F.noteCount(),over=F.overBudget();
    $('submit').disabled=!canSubmit||!n||over;
    if(canSubmit){
      var hint=$('submitHint');
      hint.textContent=!n?'Add some notes to the staff first.':over?'This tune is over the 21-byte limit. Shorten it before you submit.':'';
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

var meId=null;
get('/api/me').then(function(j){meId=j.user?j.user.id:null},function(){});

function lookup(hex){
  var id=++reqId;
  get('/api/tracks/lookup?hex='+encodeURIComponent(C.compact(hex))).then(function(j){
    if(id!==reqId)return;
    if(!j.submitted)show('new');
    else{j.mine=!!(j.track&&meId!==null&&j.track.author_id===meId);show(j.status==='approved'?'approved':'submitted',j)}
  },function(){if(id===reqId)show('new')});
}
F.onChange(function(hex,over,n){
  if(hex===lastHex){if(!$('shareBox').hidden)show('new');return}
  lastHex=hex;clearTimeout(timer);
  if(over||!n){reqId++;show('new');return}
  timer=setTimeout(function(){lookup(hex)},250);
});

$('shareBox').addEventListener('submit',function(e){
  if(!F.noteCount()||F.overBudget()){e.preventDefault();return}
  $('submitHex').value=F.hex();
});

/* Sidebar titles are links to /?t=…; with the editor running, load them in place instead. */
Array.prototype.forEach.call(document.querySelectorAll('[data-load-hex]'),function(a){
  a.addEventListener('click',function(e){
    if(e.ctrlKey||e.metaKey||e.shiftKey||e.button!==0)return;
    e.preventDefault();
    if(F.load(a.getAttribute('data-load-hex'))){
      history.replaceState(null,'',a.getAttribute('href'));F.showStaff();
    }
  });
});
})();

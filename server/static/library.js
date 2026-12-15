/* Library: Discord sign-in, submissions, browsing, ratings and role management.
   The editor works without any of this; if the server is unreachable the library says so. */
(function(){
var F=window.Flute, $=function(id){return document.getElementById(id)};
function say(t,e){F.say(t,e)}

function parseRes(r){return r.json().catch(function(){return {}}).then(function(j){if(!r.ok){var e=new Error(j.error||('Request failed ('+r.status+')'));e.status=r.status;throw e}return j})}
function apiGet(u){return fetch(u,{credentials:'same-origin'}).then(parseRes)}
function apiSend(m,u,b){return fetch(u,{method:m,credentials:'same-origin',headers:b?{'X-Requested-With':'fetch','Content-Type':'application/json'}:{'X-Requested-With':'fetch'},body:b?JSON.stringify(b):undefined}).then(parseRes)}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function btn(parent,label,fn,cls){var b=el('button',cls||null,label);b.type='button';b.onclick=fn;parent.appendChild(b);return b}

var me={user:null,permissions:[],roles:[]}, backend=null, offset=0, PAGE=25, reqId=0, timer=0, utimer=0;
function can(p){return me.permissions.indexOf(p)>=0}

function renderAuth(){
  var a=$('auth');a.textContent='';
  if(backend===false){a.appendChild(el('span','who','Library offline'))}
  else if(me.user){
    var label=me.user.name;
    if(me.roles.indexOf('admin')>=0)label+=' (admin)';else if(me.roles.indexOf('moderator')>=0)label+=' (moderator)';
    a.appendChild(el('span','who',label));
    btn(a,'Sign out',function(){apiSend('POST','/auth/logout').then(refreshMe)});
  }else if(backend){
    var l=el('a','btn','Sign in with Discord');l.href='/auth/login';a.appendChild(l);
  }
  var h=$('submitHint'),sb=$('submit');
  if(backend===false){h.textContent='Submitting needs the server.';sb.disabled=true}
  else if(!me.user){h.textContent='Sign in with Discord to submit. A moderator reviews every tune before it appears.';sb.disabled=true}
  else if(!can('track.submit')){h.textContent='Your account cannot submit tunes right now.';sb.disabled=true}
  else{h.textContent='Submits the tune on the staff under your Discord name. A moderator reviews it first.';sb.disabled=false}
  $('admincard').hidden=!can('user.manage_roles');
}
function fillScopes(){
  var s=$('scope'),cur=s.value||'approved';s.textContent='';
  var opts=[['approved','Approved tunes']];
  if(me.user)opts.push(['mine','My submissions']);
  if(can('track.review'))opts.push(['pending','Awaiting review']);
  opts.forEach(function(o){var op=el('option',null,o[1]);op.value=o[0];s.appendChild(op)});
  s.value=opts.some(function(o){return o[0]===cur})?cur:'approved';
}
function copyText(t,okMsg){
  try{navigator.clipboard.writeText(t).then(function(){say(okMsg)},function(){say('Copy was blocked by the browser.',true)})}
  catch(e){say('Copy was blocked by the browser.',true)}
}
function ratingText(t){
  if(!t.ratings)return 'No ratings yet';
  return '★ '+t.rating.toFixed(1)+' ('+t.ratings+(t.ratings===1?' rating)':' ratings)');
}
function starControl(t,meta){
  var box=el('span','stars');box.setAttribute('role','group');box.setAttribute('aria-label','Your rating');
  function paint(n){Array.prototype.forEach.call(box.children,function(b,i){b.className=i<n?'on':'';b.setAttribute('aria-pressed',String(i<(t.my_rating||0)))})}
  for(var i=1;i<=5;i++)(function(n){
    var b=btn(box,'★',function(){
      var undo=t.my_rating===n;
      var req=undo?apiSend('DELETE','/api/tracks/'+t.id+'/rating'):apiSend('PUT','/api/tracks/'+t.id+'/rating',{score:n});
      req.then(function(j){t.my_rating=j.my_rating;t.rating=j.rating;t.ratings=j.ratings;meta.textContent=metaText(t);paint(t.my_rating||0);
        say(undo?'Removed your rating for "'+t.title+'".':'Rated "'+t.title+'" '+n+(n===1?' star.':' stars.'))},
        function(e){say(e.message,true)});
    });
    b.setAttribute('aria-label','Rate '+n+(n===1?' star':' stars'));b.title=b.getAttribute('aria-label');
    b.onmouseenter=function(){paint(n)};b.onfocus=function(){paint(n)};
  })(i);
  box.onmouseleave=function(){paint(t.my_rating||0)};
  box.addEventListener('focusout',function(){paint(t.my_rating||0)});
  paint(t.my_rating||0);
  return box;
}
function metaText(t){return 'by '+t.author+' · '+t.created+(t.status==='approved'?' · '+ratingText(t):'')}
function trackRow(t){
  var row=el('div','track'),info=el('div');
  var title=el('div','t',t.title);
  if(t.status!=='approved')title.appendChild(el('span','badge '+t.status,t.status));
  info.appendChild(title);
  var metaLine=el('div','m'),meta=el('span',null,metaText(t));metaLine.appendChild(meta);
  var own=me.user&&t.author_id===me.user.id;
  if(t.status==='approved'&&can('track.rate')&&!own)metaLine.appendChild(starControl(t,meta));
  info.appendChild(metaLine);
  info.appendChild(el('div','h',t.hex));
  var acts=el('div','acts');
  btn(acts,'Load',function(){F.load(t.hex);say('Loaded "'+t.title+'" by '+t.author+'.');F.showStaff()},'primary');
  btn(acts,'Copy hex',function(){copyText(t.hex,'Copied the hex for "'+t.title+'".')});
  btn(acts,'Copy link',function(){copyText(location.origin+'/?t='+t.hex.replace(/\s+/g,''),'Copied a link to "'+t.title+'".')});
  if(can('track.review')&&t.status!=='approved')btn(acts,'Approve',function(){act('POST','/api/tracks/'+t.id+'/approve','Approved "'+t.title+'".')});
  if(can('track.review')&&t.status==='pending')btn(acts,'Reject',function(){act('POST','/api/tracks/'+t.id+'/reject','Rejected "'+t.title+'".')});
  if(can('track.delete_any')||(own&&can('track.delete_own'))){
    var d=btn(acts,'Delete',function(){
      if(d.dataset.sure!=='1'){d.dataset.sure='1';d.textContent='Confirm delete';return}
      act('DELETE','/api/tracks/'+t.id,'Deleted "'+t.title+'".');
    });
  }
  row.appendChild(info);row.appendChild(acts);return row;
}
function act(m,u,okMsg){apiSend(m,u).then(function(){say(okMsg);loadList(true)},function(e){say(e.message,true)})}
function loadList(reset){
  if(backend===false)return;
  if(reset){offset=0;$('list').textContent=''}
  var id=++reqId,scope=$('scope').value||'approved',q=$('q').value.trim(),sort=$('sort').value;
  $('sort').hidden=scope!=='approved';
  apiGet('/api/tracks?scope='+encodeURIComponent(scope)+'&sort='+sort+'&q='+encodeURIComponent(q)+'&limit='+PAGE+'&offset='+offset).then(function(j){
    if(id!==reqId)return;
    j.tracks.forEach(function(t){$('list').appendChild(trackRow(t))});
    offset+=j.tracks.length;
    $('more').hidden=offset>=j.total;
    var msg=j.total?(j.total+(j.total===1?' tune':' tunes')):(q?'No tunes match that search.':(scope==='approved'?'No approved tunes yet.':'Nothing here.'));
    if(j.total&&scope==='approved'&&!me.user)msg+='. Sign in with Discord to rate them.';
    $('libmsg').textContent=msg;
  },function(e){if(id===reqId)$('libmsg').textContent=e.message});
}
$('more').onclick=function(){loadList(false)};
$('scope').onchange=$('sort').onchange=function(){loadList(true)};
$('q').oninput=function(){clearTimeout(timer);timer=setTimeout(function(){loadList(true)},250)};

$('submit').onclick=function(){
  var title=$('title').value.trim();
  if(!title){say('Give the tune a title first.',true);$('title').focus();return}
  if(F.overBudget()){say('That tune is over the 21-byte limit.',true);return}
  $('submit').disabled=true;
  apiSend('POST','/api/tracks',{title:title,hex:F.hex()}).then(function(){
    say('Submitted "'+title+'". A moderator will review it.');$('title').value='';
    if($('scope').value==='mine')loadList(true);
  },function(e){say(e.message,true);if(e.status===401)refreshMe()}).then(renderAuth);
};

/* Roles (admins only) */
function userRow(u,allRoles){
  var row=el('div','user');
  row.appendChild(el('span','n',u.name));row.appendChild(el('span','id',u.discord_id));
  allRoles.forEach(function(r){
    var has=u.roles.indexOf(r)>=0;
    var b=btn(row,r,function(){
      apiSend('POST','/api/users/'+u.id+'/roles',{role:r,action:has?'revoke':'grant',reason:$('reason').value}).then(function(j){
        u.roles=j.roles;row.replaceWith(userRow(u,allRoles));
        say((has?'Removed ':'Gave ')+u.name+(has?' the ':' the ')+r+' role.');
        if(u.id===me.user.id)refreshMe();
      },function(e){say(e.message,true)});
    });
    b.setAttribute('aria-pressed',String(has));b.title=(has?'Revoke ':'Grant ')+r;
  });
  return row;
}
function loadUsers(){
  apiGet('/api/users?q='+encodeURIComponent($('uq').value.trim())).then(function(j){
    $('ulist').textContent='';
    j.users.forEach(function(u){$('ulist').appendChild(userRow(u,j.all_roles))});
    $('umsg').textContent=j.users.length?'Highlighted roles are granted. Click a role to grant or revoke it. Revoking member blocks submitting and rating.':'No users found.';
  },function(e){$('umsg').textContent=e.message});
}
$('uq').oninput=function(){clearTimeout(utimer);utimer=setTimeout(loadUsers,250)};

function refreshMe(){
  return apiGet('/api/me').then(function(j){
    backend=true;me=j;renderAuth();fillScopes();loadList(true);if(can('user.manage_roles'))loadUsers();
  },function(){
    backend=false;me={user:null,permissions:[],roles:[]};renderAuth();fillScopes();
    $('sort').hidden=true;$('libmsg').textContent='The library is not available right now. The editor still works.';
  });
}
if(/[?&]login=failed/.test(location.search)){say('Discord sign-in failed. Try again.',true);history.replaceState(null,'',location.pathname)}
renderAuth();fillScopes();refreshMe();
})();

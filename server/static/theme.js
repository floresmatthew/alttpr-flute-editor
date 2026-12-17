/* Loaded in <head> before the page draws, so a saved dark theme never flashes white.
   No saved choice: the CSS follows the system setting. */
(function(){
  try{
    var t=localStorage.getItem('flute-theme');
    if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t);
  }catch(e){}
})();

/* P153 (owner, 1 December 2026): the business apps (ERPNext, Frappe HR and every other Frappe app) at phone width
   look like Mail.
   - A menu button at the top left of every page opens the app's sidebar as a drawer from the left (the logo and
     module picker, then the module's own menu: the same two levels as on a desktop). Tapping the page title opens
     the same drawer instead of the framework's bottom panel.
   - Search, My Settings, Manage Dock, Reload and Edit Sidebar (the rows module-header-20261115.js puts above the
     menu) sit in a bar along the bottom, as Mail's bar does. Each button presses the row it stands for, so it runs
     the framework's own action, and it is hidden whenever that row is.
   - The page follows the window: narrowing or widening it closes the drawer and the bottom panel and lays the
     sidebar out for the new width, without a reload (it stayed folded with cut labels until a reload before).
   The framework's own phone bar stays hidden inside the Desk (session.js, owner 29 November 2026). */
(()=>{'use strict';if(window.__ufNarrowLayout)return;window.__ufNarrowLayout=true;
const PHONE='(max-width: 767.98px)',phone=matchMedia(PHONE);
const style=document.createElement('style');style.id='uf-narrow-layout';style.textContent=`
.uf-menu-button{display:none;align-items:center;justify-content:center;width:36px;height:36px;margin-right:6px;padding:0;border:0;border-radius:8px;background:transparent;color:var(--text-color);cursor:pointer;flex-shrink:0}
.uf-menu-button:hover{background:var(--control-bg)}.uf-menu-button svg{width:20px;height:20px}
.uf-bottom-bar{display:none;position:fixed;left:0;right:0;bottom:0;z-index:1019;height:60px;padding:0 4px env(safe-area-inset-bottom);background:var(--bg-color,#fff);border-top:1px solid var(--border-color);justify-content:space-around;align-items:stretch}
.uf-bottom-bar button{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:4px 2px;border:0;background:transparent;color:var(--ink-gray-6,#525252);font:inherit;font-size:11px;line-height:1.1;cursor:pointer}
.uf-bottom-bar button:hover{color:var(--text-color)}.uf-bottom-bar button[hidden]{display:none}
.uf-bottom-bar button span{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.uf-bottom-bar svg{width:20px;height:20px}
@media ${PHONE}{
 body.uf-module-header .page-head .uf-menu-button{display:inline-flex}
 body.uf-module-header .body-sidebar-container .sidebar-edge,body.uf-module-header .body-sidebar-container .sidebar-collapse-arrow{display:none!important}
 body.uf-module-header .body-sidebar-container.expanded{position:relative;z-index:1040!important}
 body.uf-module-header .body-sidebar-container:not(.expanded) .body-sidebar,body.uf-module-header .body-sidebar-container:not(.expanded) .overlay{display:none!important}
 body.uf-module-header .body-sidebar-container.expanded .body-sidebar{position:fixed!important;top:0!important;left:0!important;bottom:0;height:100%!important;width:min(300px,85vw)!important;max-width:none!important;z-index:1031!important;display:flex!important;flex-direction:column;overflow-y:auto;background:var(--bg-color,#fff);box-shadow:0 0 24px rgba(0,0,0,.18)}
 body.uf-module-header .body-sidebar-container.expanded .overlay{position:fixed!important;top:0!important;left:0!important;width:100%!important;height:100%!important;z-index:1030!important;display:block!important;background:rgba(0,0,0,.32)}
 body.uf-module-header .body-sidebar .uf-fixed-actions{display:none!important}
 body.uf-module-header.uf-bottom-bar-on .uf-bottom-bar{display:flex}
 body.uf-module-header:not(.sidebar-collapsed) .uf-bottom-bar{display:none!important}
 body.uf-module-header.uf-bottom-bar-on .main-section{padding-bottom:64px}
}
@media not ${PHONE}{
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button>span,
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button>svg:last-child:not(:first-child),
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-module-picker{display:none!important}
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button{justify-content:center}
}`;document.head.append(style);
const icon=(name,size)=>window.frappe?.utils?.icon?frappe.utils.icon(name,size||'md'):'';
const sidebar=()=>window.frappe?.app?.sidebar;
function openDrawer(){const s=sidebar();if(!s?.wrapper)return;try{frappe.ui.mobile_nav?.close_sheet?.();}catch(_){}s.wrapper.show();s.open();s.prevent_scroll?.();}
function closeDrawer(){const s=sidebar();if(s?.wrapper&&s.sidebar_expanded&&phone.matches)s.close();}
/* The rows of module-header-20261115.js that the bar stands for, in this order. */
const BAR=[['search','Search','search',a=>a.querySelector('.uf-search-row')],
 ['settings','My Settings','settings',a=>a.querySelector('.uf-user-row[data-name="settings"]')],
 ['workspace-selector','Manage Dock','monitor',a=>a.querySelector('.uf-user-row[data-name="workspace-selector"]')],
 ['reload','Reload','rotate-ccw',a=>a.querySelector('.uf-user-row[data-name="reload"]')],
 ['edit-sidebar','Edit Sidebar','pencil',a=>[...a.querySelectorAll('button')].find(b=>b.textContent.trim()==='Edit Sidebar')]];
function bar(){
 const actions=document.querySelector('.body-sidebar .uf-fixed-actions');
 let el=document.querySelector('.uf-bottom-bar');
 if(!actions||!document.body.classList.contains('uf-module-header')){document.body.classList.remove('uf-bottom-bar-on');return;}
 if(!el){el=document.createElement('nav');el.className='uf-bottom-bar';el.setAttribute('aria-label','App actions');
  for(const[key,label,glyph]of BAR){const b=document.createElement('button');b.type='button';b.dataset.key=key;b.innerHTML=icon(glyph)+'<span>'+label+'</span>';
   b.onclick=()=>{const row=BAR.find(x=>x[0]===key)[3](document.querySelector('.body-sidebar .uf-fixed-actions')||document.createElement('div'));closeDrawer();row?.click();};el.append(b);}
  document.body.append(el);}
 let shown=0;for(const[key,,,find]of BAR){const b=el.querySelector(`[data-key="${key}"]`),row=find(actions);const off=!row||row.hidden;if(b.hidden!==off)b.hidden=off;if(!off)shown++;}
 document.body.classList.toggle('uf-bottom-bar-on',shown>0);
}
function menuButtons(){
 for(const area of document.querySelectorAll('.page-head .title-area')){
  if(area.querySelector(':scope > .uf-menu-button'))continue;
  const b=document.createElement('button');b.type='button';b.className='uf-menu-button';b.title='Menu';b.setAttribute('aria-label','Menu');
  b.innerHTML=icon('menu');b.onclick=e=>{e.stopPropagation();openDrawer();};area.prepend(b);
 }
}
/* The page title opens the drawer too, not the framework's bottom panel (its title button calls open_navigation). */
function titleTap(){const nav=window.frappe?.ui?.mobile_nav;if(nav&&nav.open_navigation!==openDrawer){nav.open_navigation=openDrawer;}}
/* The window changed sides of the phone line: close what belongs to the other side and lay the sidebar out anew. */
function follow(){const s=sidebar();try{frappe.ui.mobile_nav?.close_sheet?.();}catch(_){}
 if(s?.wrapper){if(phone.matches){s.sidebar_expanded=false;s.apply_expanded_state();}else{s.load_expanded_state();s.apply_expanded_state();s.highlight_active_item?.();}}
 const main=document.querySelector('.main-section');if(main)main.style.overflow='';document.body.style.overflow='';refresh();}
let queued=false;function refresh(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;try{menuButtons();bar();titleTap();}catch(_){}});}
phone.addEventListener('change',follow);
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeDrawer();});
new MutationObserver(refresh).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','class']});
const startup=setInterval(refresh,300);setTimeout(()=>clearInterval(startup),30000);refresh();
})();

/* The Frappe app's sidebar header: a plain module name that opens a flat dropdown of the app's modules, and the
   five Desk controls (Reload, Search, My Settings, Manage Dock, Edit Sidebar) handed up to the Desk's top bar.
   Owner, 2 December 2026:
   - the module dropdown is a plain anchored list of the app's modules only, no app logo, no second level inside
     it; picking a module shows that module's own screens in the sidebar below, as the framework already does;
   - the five controls leave the sidebar and become icons in the Desk's top bar (place_holder), shown only while a
     Frappe app is open, Reload first; this frame reports which controls it has and runs the one the top bar asks for.
   The sidebar deliberately has no extra item that duplicates the portal menu (owner decision; tests/test_app_menu_link.py). */
(()=>{'use strict';if(window.__ufModuleHeader)return;window.__ufModuleHeader=true;
const style=document.createElement('style');style.textContent=`
body.uf-module-header .uf-hide-home,body.uf-module-header #desk-dock,body.uf-module-header .sidebar-header{display:none!important}
.uf-app-heading{display:flex;align-items:center;gap:8px;padding:12px;min-height:52px;flex:none;position:relative}
.uf-module-picker{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0;flex:1;border:0;background:transparent;color:var(--text-color);padding:8px;font:inherit;font-weight:600;text-align:left;border-radius:6px;cursor:pointer}
.uf-module-picker span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.uf-module-picker svg{flex-shrink:0;width:16px;height:16px;transition:transform .15s}.uf-module-picker[aria-expanded=true] svg{transform:rotate(180deg)}.uf-module-picker:hover{background:var(--control-bg)}
.uf-module-menu{position:absolute;top:calc(100% - 6px);left:10px;z-index:1040;min-width:220px;max-width:min(320px,calc(100vw - 24px));max-height:min(70vh,520px);overflow-y:auto;margin:0;padding:4px;list-style:none;border-radius:var(--border-radius-md,8px);background:var(--fg-color,#fff);color:var(--text-color);box-shadow:0 0 0 1px var(--border-color),var(--shadow-lg,0 8px 24px rgba(0,0,0,.15))}
.uf-module-menu[hidden]{display:none!important}
.uf-module-menu li{display:block;padding:7px 10px;border-radius:6px;cursor:pointer;font-size:var(--text-sm,13px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.uf-module-menu li:hover,.uf-module-menu li[aria-selected=true]{background:var(--control-bg)}
.uf-module-menu li[aria-current=true]{font-weight:600}
body.uf-module-header .body-sidebar-top{overflow-x:hidden!important;min-width:0;padding-top:4px!important}
body.uf-module-header .standard-items-band{display:none!important}
`;document.head.append(style);
let queued=false,entryHandled=false,menuEl=null,lastSig='';
const DESK=location.origin;
const sideOf=()=>window.frappe?.app?.sidebar;

// ---- the five Desk controls this frame can run; handed to the top bar, run on request ----
const CONTROLS=[
 {name:'reload',label:'Reload',run:s=>userOptions(s).find(x=>x.name==='reload')?.onclick?.()},
 {name:'search',label:'Search',run:()=>document.querySelector('.body-sidebar .navbar-modal-search-mobile,.navbar-modal-search-mobile')?.click()},
 {name:'settings',label:'My Settings',run:s=>userOptions(s).find(x=>x.name==='settings')?.onclick?.()},
 {name:'workspace-selector',label:'Manage Dock',run:s=>userOptions(s).find(x=>x.name==='workspace-selector')?.onclick?.()},
 {name:'edit-sidebar',label:'Edit Sidebar',run:s=>s?.sidebar_header?.menu_items?.().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar')?.onclick?.()},
];
function available(sidebar){
 const opts=new Set(userOptions(sidebar).map(o=>o.name));
 const hasSearch=!!document.querySelector('.body-sidebar .navbar-modal-search-mobile,.navbar-modal-search-mobile');
 const hasEdit=!!sidebar?.sidebar_header?.menu_items?.().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar');
 return CONTROLS.filter(c=>c.name==='search'?hasSearch:c.name==='edit-sidebar'?hasEdit:opts.has(c.name)).map(c=>({name:c.name,label:c.label}));
}
function sendTools(sidebar){ // tell the Desk top bar which controls to show (Reload first, by CONTROLS order)
 if(window.self===window.top)return; const tools=available(sidebar); const sig=tools.map(t=>t.name).join(',');
 if(sig===lastSig)return; lastSig=sig;
 try{window.parent.postMessage({source:'cloud-session',type:'desk-tools',tools},DESK);}catch(_){}
}
addEventListener('message',e=>{ // the top bar asks this frame to run a control
 if(e.source!==window.parent||e.data?.source!=='cloud-desk'||e.data.type!=='run-control')return;
 const c=CONTROLS.find(x=>x.name===e.data.name); if(c){try{c.run(sideOf());}catch(_){}}
});

// ---- the flat module dropdown ----
function closeMenu(){if(menuEl){menuEl.hidden=true;const b=menuEl.previousElementSibling;if(b&&b.classList.contains('uf-module-picker'))b.setAttribute('aria-expanded','false');}}
function openMenu(button,sidebar){
 if(!menuEl){menuEl=document.createElement('ul');menuEl.className='uf-module-menu';menuEl.hidden=true;menuEl.setAttribute('role','menu');button.after(menuEl);
  document.addEventListener('pointerdown',ev=>{if(!ev.target.closest('.uf-app-heading'))closeMenu();},true);
  document.addEventListener('keydown',ev=>{if(ev.key==='Escape')closeMenu();});}
 const groups=moduleGroups(sidebar);menuEl.replaceChildren();
 for(const g of groups){const li=document.createElement('li');li.textContent=g.label;li.setAttribute('role','menuitem');li.tabIndex=0;if(g.key===sidebar.current_module)li.setAttribute('aria-current','true');
  const go=()=>{closeMenu();g.onActivate();};li.addEventListener('click',go);li.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();go();}});menuEl.append(li);}
 menuEl.hidden=false;button.setAttribute('aria-expanded','true');
}

function update(){const sidebar=sideOf(),side=document.querySelector('.body-sidebar'),all=window.frappe?.boot?.module_sidebars;if(!sidebar?.current_module||!side||!all||!sidebar.sidebar_header)return;
 const module=sidebar.current_module,app=sidebar.get_sidebar_app(),appName=app?.app_name||all[module]?.app,modules=Object.keys(all).filter(k=>all[k].app===appName);if(!modules.length)return;
 document.body.classList.add('uf-module-header');side.querySelectorAll('.uf-all-apps,.uf-fixed-actions').forEach(item=>item.remove());
 let heading=side.querySelector('.uf-app-heading');if(!heading){heading=document.createElement('div');heading.className='uf-app-heading';side.prepend(heading);
  const button=document.createElement('button');button.type='button';button.className='uf-module-picker';button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');button.setAttribute('aria-label','Choose module');button.innerHTML='<span></span>'+chevron();
  button.addEventListener('click',()=>{if(menuEl&&!menuEl.hidden)closeMenu();else openMenu(button,sideOf());});
  heading.append(button);}
 const label=all[module]?.label||module,span=heading.querySelector('button span');if(span.textContent!==label)span.textContent=label;heading.title=app?.app_title||appName;
 if(menuEl&&!menuEl.hidden)openMenu(heading.querySelector('.uf-module-picker'),sidebar); // keep the open menu's current marker fresh
 sendTools(sidebar);
 for(const anchor of side.querySelectorAll('.sidebar-items a.item-anchor')){if(anchor.querySelector('.sidebar-item-label')?.textContent.trim()==='Home')(anchor.closest('.sidebar-item-container')||anchor.closest('.standard-sidebar-item')||anchor).classList.add('uf-hide-home');}
 if(!entryHandled){entryHandled=true;const u=new URL(location.href);if(u.searchParams.has('uf_entry')){const entered=u.searchParams.get('uf_entry');u.searchParams.delete('uf_entry');history.replaceState(history.state,'',u.pathname+u.search+u.hash);const target=entered&&entered!=='1'?(frappe.boot.app_data||[]).find(a=>a.app_name===entered):null;const landing=target&&sidebar.app_landing_route?sidebar.app_landing_route(target):null;if(landing&&sidebar.is_desk_route&&sidebar.is_desk_route(landing)&&landing.split('?')[0]!==u.pathname){frappe.set_route(landing);refresh();}}}
}
const chevron=()=>{try{return frappe.utils.icon('chevron-down','sm');}catch(_){return '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 9 6 6 6-6"/></svg>';}};

/* P170: level 1 is each module (workspace) of the current Frappe app. Picking it opens that module (the framework
   shows its own screens in the sidebar). Non-Frappe apps (Drive, Mail, Documents, Chat) are separate and never reach here. */
function moduleGroups(sidebar){const all=frappe.boot?.module_sidebars||{};const current=sidebar.get_sidebar_app?.();const app=current?.app_name||all[sidebar.current_module]?.app;
 return Object.entries(all).filter(([k,v])=>v.app===app).map(([key,v])=>({key,label:v.label||key,onActivate:()=>{try{sidebar.open_module(key);}catch(_){}refresh();}}));}
function userOptions(sidebar){try{return(sidebar.user_menu_options?.()||[]).flatMap(g=>g.options||[]).filter(o=>{try{return!o.condition||o.condition();}catch(_){return false;}});}catch(_){return[];}}
function refresh(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;update();});}
new MutationObserver(refresh).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['data-title']});let wired=false;const startup=setInterval(()=>{refresh();if(!wired&&window.jQuery){wired=true;jQuery(document).on('page-change sidebar-expand',refresh);}},250);setTimeout(()=>clearInterval(startup),30000);addEventListener('focus',refresh);addEventListener('pageshow',refresh);addEventListener('online',refresh);document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refresh();});refresh();})();

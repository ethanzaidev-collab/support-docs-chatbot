"use strict";(()=>{var l=document.currentScript,d=l?new URL(l.src).origin:"",m=`
:host { all: initial; }
button { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; display: flex; align-items: center; gap: 8px;
  height: 48px; padding: 0 20px 0 16px; border: 0; border-radius: 24px; background: #0b5d57; color: #fff; cursor: pointer;
  font: 600 15px/1 system-ui, sans-serif; box-shadow: 0 2px 10px rgba(16, 32, 30, .25); }
button:hover { background: #084842; }
button:focus-visible { outline: 3px solid #ffe45c; outline-offset: 2px; }
button[hidden], iframe[hidden] { display: none; }
iframe { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; width: 400px; height: min(660px, calc(100vh - 40px));
  border: 0; border-radius: 12px; background: #fff; box-shadow: 0 8px 40px rgba(16, 32, 30, .28); color-scheme: light; }
iframe.wide { width: min(860px, calc(100vw - 40px)); }
@media (max-width: 520px) {
  iframe, iframe.wide { inset: 0; width: 100%; height: 100%; border-radius: 0; }
}`;function p(){let s=document.createElement("div"),a=s.attachShadow({mode:"closed"}),c=document.createElement("style");c.textContent=m;let e=document.createElement("button");e.type="button",e.setAttribute("aria-expanded","false");let i=document.createElementNS("http://www.w3.org/2000/svg","svg");i.setAttribute("width","20"),i.setAttribute("height","20"),i.setAttribute("viewBox","0 0 20 20"),i.setAttribute("aria-hidden","true");let o=document.createElementNS("http://www.w3.org/2000/svg","path");o.setAttribute("d","M3 3h14v11H9l-4 3.5V14H3z"),o.setAttribute("fill","none"),o.setAttribute("stroke","currentColor"),o.setAttribute("stroke-width","1.8"),o.setAttribute("stroke-linejoin","round"),i.append(o),e.append(i,"Get help"),a.append(c,e),document.body.append(s);let t=null,u=()=>{t||(t=document.createElement("iframe"),t.title="Help chat",t.src=`${d}/embed`,t.setAttribute("sandbox","allow-scripts allow-same-origin allow-forms"),a.append(t)),t.hidden=!1,e.hidden=!0,e.setAttribute("aria-expanded","true"),t.focus()},b=()=>{t&&(t.hidden=!0),e.hidden=!1,e.setAttribute("aria-expanded","false"),e.focus()};e.addEventListener("click",u),window.addEventListener("message",n=>{if(!t||n.origin!==d||n.source!==t.contentWindow)return;let r=n.data?.supportbot;r==="close"?b():r==="wide"?t.classList.add("wide"):r==="narrow"&&t.classList.remove("wide")})}d&&(document.body?p():document.addEventListener("DOMContentLoaded",p));})();

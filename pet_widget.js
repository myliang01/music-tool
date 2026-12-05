!function(t,e){"object"==typeof exports&&"undefined"!=typeof module?module.exports=e():"function"==typeof define&&define.amd?define(e):(t="undefined"!=typeof globalThis?globalThis:t||self).SakanaWidget=e()}(this,(function(){"use strict";
/* 老陈音乐工具 · 桌面宠物猫（可互动）：摸头/拖拽弹跳/眨眼/摆尾/切换/亲密度 */
var SAKANA={
  CHISATO:{key:"CHISATO",name:"奶糖",color:"#f3c98f",body:"#fff6e8",eye:"#2b2b2b",blush:"#f6b8c0"},
  TAKINA:{key:"TAKINA",name:"芝麻",color:"#8f9bab",body:"#eef1f6",eye:"#2b2b2b",blush:"#c9d3e0"}
};
var CAT_W=120,CAT_H=156;
var IDLE_TIPS=["喵~ 一起听歌吧","摸摸我的头呀","拖拽我试试","老陈出品 · 必属精品","今天也要开心哦","记得买授权哦~"];
var PET_TIPS=["好舒服呀~","喵呜~ 再摸一下","开心！","呼噜呼噜…"];

function el(tag,css,cls){var n=document.createElement(tag);if(css)n.style.cssText=css;if(cls)n.className=cls;return n;}

function svgCat(th,mood){
  var closed=mood==="happy";
  var eyes=closed
    ? '<path d="M44 76 Q47 72 50 76 M70 76 Q73 72 76 76" stroke="'+th.eye+'" stroke-width="2.4" fill="none" stroke-linecap="round"/>'
    : '<ellipse cx="47" cy="76" rx="4" ry="5.5" fill="'+th.eye+'"/><ellipse cx="73" cy="76" rx="4" ry="5.5" fill="'+th.eye+'"/><circle cx="48.5" cy="74" r="1.3" fill="#fff"/><circle cx="74.5" cy="74" r="1.3" fill="#fff"/>';
  var mouth=closed
    ? '<path d="M55 87 Q60 93 65 87" stroke="'+th.eye+'" stroke-width="2" fill="none" stroke-linecap="round"/>'
    : '<path d="M56 88 Q60 92 64 88" stroke="'+th.eye+'" stroke-width="2" fill="none" stroke-linecap="round"/>';
  return '<svg width="'+CAT_W+'" height="'+CAT_H+'" viewBox="0 0 120 156" xmlns="http://www.w3.org/2000/svg">'+
   '<defs><linearGradient id="fur" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="'+th.body+'"/><stop offset="1" stop-color="'+th.color+'"/></linearGradient></defs>'+
   '<g id="tail" style="transform-origin:90px 118px;animation:pet-tail 1.3s ease-in-out infinite">'+
     '<path d="M92 112 Q122 100 113 68 Q108 52 96 60 Q107 72 100 92 Q94 105 86 106Z" fill="url(#fur)"/></g>'+
   '<ellipse cx="60" cy="122" rx="34" ry="26" fill="url(#fur)"/>'+
   '<path d="M36 68 L30 38 L53 54Z" fill="'+th.color+'"/><path d="M84 68 L90 38 L67 54Z" fill="'+th.color+'"/>'+
   '<path d="M38 62 L36 46 L49 56Z" fill="'+th.blush+'"/><path d="M82 62 L84 46 L71 56Z" fill="'+th.blush+'"/>'+
   '<circle cx="60" cy="76" r="34" fill="url(#fur)"/>'+
   eyes+
   '<path d="M60 84 L56 81 M60 84 L64 81" stroke="'+th.blush+'" stroke-width="1.6" fill="none" stroke-linecap="round"/>'+
   mouth+
   '<g stroke="#9b8b7a" stroke-width="1" opacity="0.65"><path d="M40 84 L20 80 M40 88 L20 90 M80 84 L100 80 M80 88 L100 90"/></g>'+
   '<ellipse cx="60" cy="136" rx="20" ry="6" fill="#000" opacity="0.1"/>'+
   '<text x="60" y="150" text-anchor="middle" font-size="10" fill="#64748b">'+th.name+'</text>'+
   '</svg>';
}

function ensureStyle(){
  if(document.getElementById("pet-cat-style"))return;
  var s=document.createElement("style");s.id="pet-cat-style";
  s.textContent="@keyframes pet-tail{0%,100%{transform:rotate(-8deg)}50%{transform:rotate(12deg)}}"+
    "@keyframes pet-heart{0%{transform:translateY(0) scale(.6);opacity:1}100%{transform:translateY(-46px) scale(1.3);opacity:0}}";
  document.head.appendChild(s);
}

function SakanaWidget(opts){
  this.opts=opts||{};
  this.theme=(this.opts.character==="takina")?SAKANA.TAKINA:SAKANA.CHISATO;
  this.domWrapper=null;this._dom=null;this._affinity=0;this._paused=false;
}
SakanaWidget.getCharacter=function(k){return SAKANA[k]||SAKANA.CHISATO;};
SakanaWidget.registerCharacter=function(k,v){SAKANA[k]=v;};

SakanaWidget.prototype.mount=function(sel){
  ensureStyle();
  var host=typeof sel==="string"?document.querySelector(sel):sel;
  if(!host)throw new Error("Invalid mounting element");
  var self=this;
  var wrap=el("div","position:relative;width:"+CAT_W+"px;height:"+CAT_H+"px;cursor:grab;user-select:none;touch-action:none;transform-origin:60px 140px;");
  wrap.innerHTML=svgCat(this.theme,"idle");

  var bubble=el("div","position:absolute;top:2px;left:50%;transform:translateX(-50%) scale(0);background:#fff;border:2px solid #2563eb;border-radius:12px;padding:5px 10px;font:12px/1.4 sans-serif;color:#1d4ed8;white-space:nowrap;box-shadow:0 4px 12px rgba(0,0,0,.16);transition:transform .18s;pointer-events:none;z-index:4;");
  wrap.appendChild(bubble);

  var bar=el("div","position:absolute;bottom:2px;left:50%;transform:translateX(-50%);display:flex;gap:4px;z-index:3;");
  var btnPet=el("button","border:0;border-radius:10px;background:#f472b6;color:#fff;font:11px sans-serif;padding:2px 8px;cursor:pointer;","pet-cat-btn");
  btnPet.textContent="摸头";
  var btnSwitch=el("button","border:0;border-radius:10px;background:#60a5fa;color:#fff;font:11px sans-serif;padding:2px 8px;cursor:pointer;","pet-cat-btn");
  btnSwitch.textContent="换一只";
  bar.appendChild(btnPet);bar.appendChild(btnSwitch);
  wrap.appendChild(bar);

  host.appendChild(wrap);this.domWrapper=wrap;this._dom=host;

  var vx=0,vy=0,angle=0,av=0,dragging=false,lastX=0,lastY=0,px=0,py=0,mood="idle",moodTimer=null,blinkTimer=null;
  function paint(){wrap.innerHTML=svgCat(self.theme,mood);wrap.appendChild(bubble);wrap.appendChild(bar);}
  function say(text){bubble.textContent=text;bubble.style.transform="translateX(-50%) scale(1)";clearTimeout(say._t);say._t=setTimeout(function(){bubble.style.transform="translateX(-50%) scale(0)";},2200);}
  function hearts(){
    for(var i=0;i<3;i++){(function(k){var h=el("div","position:absolute;left:"+(38+k*18)+"px;top:52px;font-size:18px;color:#f43f5e;pointer-events:none;z-index:5;animation:pet-heart .9s ease-out forwards;");h.textContent="❤";wrap.appendChild(h);setTimeout(function(){if(h.parentNode)h.parentNode.removeChild(h);},950);})(i);}
  }
  function happy(){
    mood="happy";paint();hearts();self._affinity++;
    say(PET_TIPS[Math.floor(Math.random()*PET_TIPS.length)]+"（亲密度 "+self._affinity+"）");
    clearTimeout(moodTimer);moodTimer=setTimeout(function(){mood="idle";paint();},1500);
  }
  function blink(){if(mood==="happy"||self._paused)return;mood="happy";paint();setTimeout(function(){if(mood==="happy"){mood="idle";paint();}},180);}
  function scheduleBlink(){blinkTimer=setTimeout(function(){blink();scheduleBlink();},3200+Math.random()*2600);}
  scheduleBlink();

  function step(){
    if(self._paused){requestAnimationFrame(step);return;}
    if(!dragging){vx+=-px*0.06;vy+=-py*0.05;px+=vx;py+=vy;vx*=0.92;vy*=0.92;av+=-angle*0.12;av*=0.88;angle+=av;angle*=0.96;}
    wrap.style.transform="translate("+px.toFixed(1)+"px,"+py.toFixed(1)+"px) rotate("+angle.toFixed(2)+"deg)";
    requestAnimationFrame(step);
  }
  requestAnimationFrame(step);

  wrap.addEventListener("pointerdown",function(ev){
    if(ev.target===btnPet||ev.target===btnSwitch)return;
    dragging=true;lastX=ev.clientX;lastY=ev.clientY;
    try{wrap.setPointerCapture(ev.pointerId);}catch(e){}
    wrap.style.cursor="grabbing";av=0;
  });
  wrap.addEventListener("pointermove",function(ev){
    if(!dragging)return;var dx=ev.clientX-lastX,dy=ev.clientY-lastY;
    px+=dx;py+=dy;av=dx*0.06;lastX=ev.clientX;lastY=ev.clientY;
  });
  wrap.addEventListener("pointerup",function(){dragging=false;wrap.style.cursor="grab";vx=0;vy=0;});
  wrap.addEventListener("click",function(ev){
    if(ev.target===btnPet){happy();return;}
    if(ev.target===btnSwitch){self.switchCharacter();say("我是"+self.theme.name+"~");return;}
  });

  this.mount=function(s){host=s||host;host.appendChild(wrap);return this;};
  this.switchCharacter=function(){this.theme=(this.theme===SAKANA.CHISATO)?SAKANA.TAKINA:SAKANA.CHISATO;paint();};
  this.setCharacter=function(k){this.theme=SAKANA[k]||SAKANA.CHISATO;paint();};
  this.pet=function(){happy();};
  this.getAffinity=function(){return this._affinity;};
  this.pause=function(){this._paused=true;};
  this.play=function(){this._paused=false;};
  this.confirmRunning=function(){return true;};
  setTimeout(function(){say(IDLE_TIPS[Math.floor(Math.random()*IDLE_TIPS.length)]);},1200);
  return this;
};
return SakanaWidget;
}));

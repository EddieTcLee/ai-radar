try{var t=localStorage.getItem("theme");if(t)document.documentElement.dataset.theme=t}catch(e){}
document.addEventListener("DOMContentLoaded",function(){
  var root=document.documentElement, btn=document.getElementById("theme");
  btn.onclick=function(){
    var dark=root.dataset.theme?root.dataset.theme==="dark":matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme=dark?"light":"dark";
    try{localStorage.setItem("theme",root.dataset.theme)}catch(e){}
  };

  var readout=document.getElementById("readout");
  if(!readout)return; // 介紹頁只有深淺色切換
  var base=readout.textContent;
  document.querySelectorAll(".scope a").forEach(function(el){
    var show=function(){readout.innerHTML="";var b=document.createElement("b");b.textContent=el.dataset.name;readout.append(b," ",el.dataset.stars+" 顆星")};
    var hide=function(){readout.textContent=base};
    el.addEventListener("mouseenter",show);el.addEventListener("focus",show);
    el.addEventListener("mouseleave",hide);el.addEventListener("blur",hide);
  });

  function pick(group,attr,apply){
    group.addEventListener("click",function(e){
      var c=e.target.closest(".chip");if(!c)return;
      group.querySelectorAll(".chip").forEach(function(x){x.setAttribute("aria-pressed",x===c)});
      apply(c.dataset[attr]);
    });
  }
  var lang="";
  pick(document.querySelector("#repos .filters"),"lang",function(v){
    lang=v;var n=0;
    document.querySelectorAll(".repo").forEach(function(r){var ok=!v||r.dataset.lang===v;r.hidden=!ok;n+=ok});
    document.getElementById("repos-empty").hidden=n>0;
  });

  var src="",q=document.getElementById("q");
  function filterNews(){
    var t=q.value.trim().toLowerCase(),total=0;
    document.querySelectorAll(".day").forEach(function(d){
      var n=0;
      d.querySelectorAll("li").forEach(function(li){
        var ok=(!src||li.dataset.source===src)&&(!t||li.firstChild.textContent.toLowerCase().indexOf(t)>-1);
        li.hidden=!ok;n+=ok;
      });
      d.hidden=!n;total+=n;
    });
    document.getElementById("news-empty").hidden=total>0;
  }
  pick(document.querySelector("#news .filters"),"source",function(v){src=v;filterNews()});
  q.addEventListener("input",filterNews);
});

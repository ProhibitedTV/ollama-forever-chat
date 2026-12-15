"use strict";
const el=id=>document.getElementById(id);
let token="",blob=null,url=null,busy=false;
const status=s=>el("status").textContent=s;
function controls(){
    el("join").disabled=busy||!!token;
    el("start").disabled=busy||!token||!!mic.current||!!blob;
    el("stop").disabled=!mic.current;
    el("discard").disabled=busy||(!mic.current&&!blob);
    el("submit").disabled=busy||!token||!blob||!!mic.current;
}
function clear(){
    blob=null;el("preview").pause();el("preview").removeAttribute("src");el("preview").load();
    if(url)URL.revokeObjectURL(url);url=null;
}
async function api(path,key,data,raw=false){
    const r=await fetch("/api/"+path,{method:"POST",headers:{"Authorization":"Bearer "+key,
        "Content-Type":raw?"audio/wav":"application/json"},body:raw?data:JSON.stringify(data),
        cache:"no-store",signal:AbortSignal.timeout(10000)});
    if(!r.ok){const e=new Error("Request refused or expired ("+r.status+")");e.status=r.status;throw e;}
    return r.json();
}
const mic=new CallerMic(b=>{clear();blob=b;url=URL.createObjectURL(b);el("preview").src=url;controls();},s=>{status(s);controls();});
el("join").onclick=async()=>{
    busy=true;controls();
    try{const r=await api("join",el("invite").value,{adult_confirmed:el("adult").checked,
        ai_notice:el("ai").checked,recording_consent:el("record").checked,broadcast_consent:el("broadcast").checked});
        token=r.token;el("invite").value="";status("Ready to record.");
    }catch(e){status(e.message);}finally{busy=false;controls();}
};
el("start").onclick=async()=>{if(!token||busy)return;try{await mic.start();}catch(e){status(e.message);}finally{controls();}};
el("stop").onclick=()=>mic.stop();
el("discard").onclick=()=>{mic.cancel();clear();controls();status("Message discarded.");};
el("submit").onclick=async()=>{
    if(!blob||!token||busy)return;
    busy=true;controls();
    try{const r=await api("caller/audio",token,blob,true);if(r.accepted!==true)throw new Error("Unexpected response");
        token="";clear();status("Message received for screening. You may leave now. Airtime is not guaranteed.");
    }catch(e){if(e.status===403){token="";status("Session expired. Delivery is uncertain; do not assume it aired.");}
        else status(e.message+" You may retry the same recording; duplicate submissions are suppressed within the receipt window.");}
    finally{busy=false;controls();}
};
window.addEventListener("pagehide",()=>{mic.cancel();clear();token="";});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&mic.current){mic.cancel();clear();controls();}});
controls();

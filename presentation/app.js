"use strict";
const el=id=>document.getElementById(id);
const messages={preparing:["Preparing the next segment","Stand by for more from the Night Signal."],break:["We'll be right back","An instrumental intermission while the hosts prepare."],reserve:["We’ll be right back","The Night Signal music reserve is playing."],bumper:["Back to the Night Signal","The next segment is about to begin."],stopped:["Rehearsal complete","The recording rehearsal has stopped."],failed:["Station standby","The recording rehearsal encountered a problem."],standby:["Stand by","Presentation signal unavailable."]};
let busy=false,last=0;
function render(d){
    const phase=d&&!d.stale&&(d.phase==="speech"||Object.hasOwn(messages,d.phase))?d.phase:"standby";
    el("screen").dataset.phase=phase;
    if(phase==="speech")return;
    const [title,message]=messages[phase];
    el("headline").textContent=title;el("message").textContent=message;
    el("detail").textContent=d&&!d.stale&&d.sequence!==null?"OFF-AIR · EVENT "+d.sequence:"REHEARSAL ONLY";
}
async function poll(){
    if(busy)return;
    busy=true;
    try{
        const r=await fetch("/api/presentation",{cache:"no-store",signal:AbortSignal.timeout(2000)});
        if(!r.ok)throw new Error("Unavailable");
        const data=await r.json();last=performance.now();render(data);
    }catch(_){render(null);}
    finally{busy=false;}
}
poll();setInterval(poll,750);
setInterval(()=>{if(performance.now()-last>5000)render(null);},1000);

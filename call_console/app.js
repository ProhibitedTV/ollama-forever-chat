"use strict";
const el=id=>document.getElementById(id);
let callerToken="", clip=null, reviewed=null, blobUrl=null, audioGeneration=0;
const producer=()=>el("producer").value;
async function api(path,key,data={},raw=false) {
    const response=await fetch("/api/"+path,{method:"POST",headers:{
        "Authorization":"Bearer "+key,"Content-Type":raw?"audio/wav":"application/json"},
        body:raw?data:JSON.stringify(data),cache:"no-store"});
    if(!response.ok) throw new Error("Request refused, closed or expired ("+response.status+")");
    return response.headers.get("Content-Type").startsWith("audio/")?response.blob():response.json();
}
function action(id,where,fn) {
    el(id).addEventListener("click",async()=>{
        el(id).disabled=true;
        try {await fn();} catch(e) {el(where).textContent=e.message;}
        finally {if(id!=="approve")el(id).disabled=false;}
    });
}
function clearPlayer(){
    audioGeneration++; reviewed=null; el("approve").disabled=true;
    el("player").pause(); el("player").removeAttribute("src"); el("player").load();
    if(blobUrl)URL.revokeObjectURL(blobUrl); blobUrl=null;
}
function play(blob){
    clearPlayer(); blobUrl=URL.createObjectURL(blob); el("player").src=blobUrl;
}
async function status(){
    const s=await api("caller/status",callerToken);
    el("callerMessage").textContent=s.state+(s.review_pending?" — awaiting audio review":"");
}
async function refresh(){
    const s=await api("producer/status",producer());
    el("producerMessage").textContent=s.enabled?"Calls open":"Calls closed";
    const queue=el("queue");queue.replaceChildren();
    for(const call of s.calls){
        const item=document.createElement("div");
        const detail=document.createElement("p");
        detail.textContent=call.alias+" — "+call.state+" — "+call.pitch;item.append(detail);
        for(const [label,command,data] of [
            ...(call.state==="waiting"?[["Screen in","screen",{id:call.id,approved:true}],["Reject","screen",{id:call.id,approved:false}]]:[]),
            ["Disconnect","disconnect",{id:call.id}]]){
            const b=document.createElement("button");b.textContent=label;
            b.addEventListener("click",async()=>{try{await api("producer/"+command,producer(),data);await refresh();}catch(e){el("producerMessage").textContent=e.message;}});
            item.append(b);
        }
        queue.append(item);
    }
    if(!clip||!s.clip||clip.id!==s.clip.id)clearPlayer();
    clip=s.clip;
    el("clipStatus").textContent=clip?((clip.frames/24000).toFixed(1)+" s — "+(clip.approved?"approved":"needs review")):"No pending utterance";
}
action("join","callerMessage",async()=>{
    if(callerToken)throw new Error("Hang up before joining again");
    const s=await api("join",el("invite").value,{alias:el("alias").value,pitch:el("pitch").value,
        adult_confirmed:el("adult").checked,ai_notice:el("ai").checked,recording_consent:el("record").checked,broadcast_consent:el("broadcast").checked});
    callerToken=s.token;el("invite").value="";await status();
});
action("callerStatus","callerMessage",status);
action("sendAudio","callerMessage",async()=>{
    const file=el("wav").files[0];
    if(!file||file.size>964096)throw new Error("Choose a bounded WAV");
    await api("caller/audio",callerToken,file,true);await status();
});
action("hangup","callerMessage",async()=>{
    try{await api("caller/hangup",callerToken);}finally{callerToken="";el("callerMessage").textContent="Call closed";el("wav").value="";}
});
for(const [id,command,data] of [["open","enable",{enabled:true}],["close","enable",{enabled:false}],["accept","accept",{}],["dump","dump",{}]]){
    action(id,"producerMessage",async()=>{await api("producer/"+command,producer(),data);await refresh();});
}
action("refresh","producerMessage",refresh);
function selection(){if(!clip)throw new Error("Refresh queue first");return{id:clip.id,sha256:clip.sha256};}
action("preview","producerMessage",async()=>{
    const selected=selection(), generation=++audioGeneration;
    const blob=await api("producer/preview",producer(),selected);
    if(generation!==audioGeneration||!clip||clip.id!==selected.id)return;
    play(blob);reviewed=selected;
});
el("player").addEventListener("ended",()=>{
    if(reviewed&&clip&&reviewed.id===clip.id)el("approve").disabled=false;
});
action("approve","producerMessage",async()=>{
    if(!reviewed||!clip||reviewed.id!==clip.id)throw new Error("Listen to the current clip first");
    await api("producer/decide",producer(),{...reviewed,approved:true});await refresh();
});
action("reject","producerMessage",async()=>{await api("producer/decide",producer(),{...selection(),approved:false});await refresh();});
action("take","producerMessage",async()=>{
    const blob=await api("producer/take",producer(),selection());await refresh();play(blob);
});

api("mode","").then(mode=>{if(mode.autonomous){el("producerDesk").hidden=true;el("callerMessage").textContent="Autonomous screening enabled. Join and refresh your status.";}}).catch(()=>{});

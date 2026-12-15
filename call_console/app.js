"use strict";
const el=id=>document.getElementById(id);
let callerToken="", clip=null, reviewed=null, blobUrl=null, audioGeneration=0;
let micBlob=null,micUrl=null,callerActive=false,statusBusy=false,modeAutonomous=false;
let returnUrl=null,returnBusy=false,callerBlocked=true,replyAwaitingPlayback=false;
const producer=()=>el("producer").value;
async function api(path,key,data={},raw=false) {
    const response=await fetch("/api/"+path,{method:"POST",headers:{
        "Authorization":"Bearer "+key,"Content-Type":raw?"audio/wav":"application/json"},
        body:raw?data:JSON.stringify(data),cache:"no-store"});
    if(!response.ok){const error=new Error("Request refused, closed or expired ("+response.status+")");error.status=response.status;throw error;}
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
    if(!callerToken||statusBusy)return;
    statusBusy=true;const key=callerToken;
    try{
        const s=await api("caller/status",key);
        if(key!==callerToken)return;
        callerActive=s.state==="active";
        if(!callerActive){mic.cancel();clearMic();clearReturn();}
        callerBlocked=!!(s.review_pending||s.host_pending||s.return_pending);
        if(callerActive&&s.return_pending&&!returnBusy)await fetchReturn(key);
        if(key!==callerToken)return;
        el("callerMessage").textContent=s.state+(s.review_pending?" — screening audio":s.host_pending?" — waiting for host":s.return_pending?" — preparing host reply":"");
        updateMicControls();
    }catch(e){if(key===callerToken){callerActive=false;callerBlocked=true;mic.cancel();clearMic();clearReturn();if(e.status===403)callerToken="";updateMicControls();el("callerMessage").textContent=e.status===403?"Call ended or expired. Join again with an invitation.":e.message;}throw e;}
    finally{statusBusy=false;}
}
function updateMicControls(){
    const blocked=!callerActive||callerBlocked||replyAwaitingPlayback||returnBusy;
    el("startMic").disabled=blocked||!!mic.current||!!micBlob;
    el("sendAudio").disabled=blocked||!!mic.current;
    el("submitMic").disabled=blocked||!micBlob;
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
    if(!callerActive||callerBlocked||replyAwaitingPlayback||mic.current)throw new Error("Wait for your turn");
    if(!file||file.size>964096)throw new Error("Choose a bounded WAV");
    callerBlocked=true;updateMicControls();
    try{await api("caller/audio",callerToken,file,true);}finally{await status();}
});
action("hangup","callerMessage",async()=>{
    const key=callerToken;callerToken="";callerActive=false;mic.cancel();clearMic();clearReturn();el("startMic").disabled=true;
    try{await api("caller/hangup",key);}finally{el("callerMessage").textContent="Call closed";el("wav").value="";}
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

function clearMic(){
    micBlob=null;el("micPreview").pause();el("micPreview").removeAttribute("src");el("micPreview").load();
    if(micUrl)URL.revokeObjectURL(micUrl);micUrl=null;
    el("submitMic").disabled=true;el("stopMic").disabled=true;el("cancelMic").disabled=true;
}
const mic=new CallerMic(blob=>{
    if(!callerActive)return;
    clearMic();micBlob=blob;micUrl=URL.createObjectURL(blob);el("micPreview").src=micUrl;
    el("submitMic").disabled=false;el("cancelMic").disabled=false;
},message=>{
    el("micStatus").textContent=message;
    el("stopMic").disabled=!mic.current;el("cancelMic").disabled=!mic.current&&!micBlob;
    updateMicControls();
});
el("startMic").addEventListener("click",async()=>{
    if(!callerActive||!callerToken||callerBlocked||replyAwaitingPlayback||mic.current||micBlob)return;
    el("startMic").disabled=true;el("stopMic").disabled=false;el("cancelMic").disabled=false;
    el("micStatus").textContent="Requesting microphone permission";
    try{await mic.start();}catch(e){el("micStatus").textContent=e.message;clearMic();el("startMic").disabled=!callerActive;}
});
el("stopMic").addEventListener("click",()=>mic.stop());
el("cancelMic").addEventListener("click",()=>{mic.cancel();clearMic();el("micStatus").textContent="Recording discarded";updateMicControls();});
el("submitMic").addEventListener("click",async()=>{
    if(!callerActive||!callerToken||callerBlocked||replyAwaitingPlayback||!micBlob)return;
    const blob=micBlob,key=callerToken;callerBlocked=true;updateMicControls();
    try{await api("caller/audio",key,blob,true);if(key===callerToken){clearMic();el("micStatus").textContent="Utterance submitted";await status();}}
    catch(e){if(key===callerToken){el("micStatus").textContent=e.message;await status().catch(()=>{});}}
});
window.addEventListener("pagehide",()=>{mic.cancel();clearMic();clearReturn();});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&mic.current){mic.cancel();clearMic();el("micStatus").textContent="Recording canceled when page became hidden";}});
setInterval(()=>{if(callerToken)status().catch(()=>{});},1500);
api("mode","").then(mode=>{modeAutonomous=mode.autonomous;if(mode.autonomous){el("producerDesk").hidden=true;el("callerMessage").textContent="Autonomous screening enabled. Join and wait for admission.";}}).catch(()=>{});

function clearReturn(){
    const p=el("returnPlayer");p.pause();p.removeAttribute("src");p.load();
    if(returnUrl)URL.revokeObjectURL(returnUrl);returnUrl=null;replyAwaitingPlayback=false;
    el("returnStatus").textContent="";
}
async function fetchReturn(key){
    returnBusy=true;
    try{
        const result=await api("caller/return",key);
        if(key!==callerToken)return;
        if(result instanceof Blob){
            clearReturn();
            returnUrl=URL.createObjectURL(result);
            const p=el("returnPlayer");p.src=returnUrl;replyAwaitingPlayback=true;
            mic.cancel();clearMic();updateMicControls();
            el("returnStatus").textContent="Host reply ready — play to listen privately.";
            try{await p.play();}catch(_){/* browser autoplay policy: user can press play */}
        }else el("returnStatus").textContent="Waiting for host reply…";
    }finally{returnBusy=false;updateMicControls();}
}
el("returnPlayer").addEventListener("ended",()=>{replyAwaitingPlayback=false;updateMicControls();});
el("returnPlayer").addEventListener("play",()=>{replyAwaitingPlayback=true;mic.cancel();clearMic();updateMicControls();});
el("returnPlayer").addEventListener("error",()=>{clearReturn();updateMicControls();});

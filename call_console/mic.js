/* Microphone capture lives entirely in the caller's browser until explicit submit. */
"use strict";
class CallerMic {
    constructor(onReady,onState){
        this.onReady=onReady;this.onState=onState;this.current=null;this.generation=0;
    }
    async start(){
        if(this.current)throw new Error("Microphone already active");
        const generation=++this.generation;
        const state={stream:null,context:null,node:null,source:null,chunks:[],length:0,timer:null,stopTimer:null,stopping:false};
        this.current=state;
        try{
            if(!navigator.mediaDevices?.getUserMedia||!window.AudioContext)throw new Error("Secure-context microphone unavailable");
            state.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true},video:false});
            if(this.current!==state||generation!==this.generation){state.stream.getTracks().forEach(t=>t.stop());return;}
            state.context=new AudioContext();
            await state.context.resume();
            if(this.current!==state)return;
            await state.context.audioWorklet.addModule("/capture-worklet.js");
            if(this.current!==state)return;
            state.source=state.context.createMediaStreamSource(state.stream);
            state.node=new AudioWorkletNode(state.context,"night-signal-capture",{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1]});
            state.node.port.onmessage=e=>{
                if(this.current!==state)return;
                if(e.data.chunk instanceof Float32Array){
                    const limit=state.context.sampleRate*20;
                    if(state.length+e.data.chunk.length>limit){this.cancel();this.onState("Capture exceeded limit");return;}
                    state.chunks.push(e.data.chunk);state.length+=e.data.chunk.length;
                }
                if(e.data.done)this.finish(state);
            };
            state.node.onprocessorerror=()=>{if(this.current===state){this.cancel();this.onState("Microphone processing failed");}};
            for(const track of state.stream.getTracks())track.addEventListener("ended",()=>{if(this.current===state){this.cancel();this.onState("Microphone disconnected");}},{once:true});
            state.source.connect(state.node);state.node.connect(state.context.destination);
            state.timer=setTimeout(()=>this.stop(),20000);
            this.onState("Recording — microphone active");
        }catch(e){
            if(this.current===state){this.cancel();throw e;}
        }
    }
    stop(){
        const state=this.current;
        if(!state)return;
        if(!state.node){this.cancel();this.onState("Recording canceled");return;}
        if(state.stopping)return;
        state.stopping=true;
        state.node.port.postMessage("stop");
        // If the processor never acknowledges, discard rather than send partial audio.
        state.stopTimer=setTimeout(()=>{if(this.current===state){this.cancel();this.onState("Recording timed out");}},1000);
    }
    finish(state){
        if(this.current!==state)return;
        let buffer;
        try{
            const rate=state.context.sampleRate,samples=new Float32Array(state.length);
            let offset=0;
            for(const chunk of state.chunks){samples.set(chunk,offset);offset+=chunk.length;}
            buffer=NightSignalPCM.wav(samples,rate);
        }catch(e){this.cancel();this.onState(e.message);return;}
        this.cancel();this.onReady(new Blob([buffer],{type:"audio/wav"}));this.onState("Recording ready — review or submit");
    }
    cancel(){
        ++this.generation;
        const state=this.current;this.current=null;
        if(!state)return;
        clearTimeout(state.timer);clearTimeout(state.stopTimer);
        if(state.node){state.node.port.onmessage=null;state.node.disconnect();}
        if(state.source)state.source.disconnect();
        if(state.stream)state.stream.getTracks().forEach(t=>t.stop());
        if(state.context)state.context.close().catch(()=>{});
        state.chunks.length=0;
    }
}

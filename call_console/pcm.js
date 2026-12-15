/* Bounded PCM resampling and canonical WAV serialization. */
(function(root){
"use strict";
const RATE=24000, MAX_SECONDS=20;
function wav(samples,inputRate){
    if(!(samples instanceof Float32Array)||!Number.isInteger(inputRate)||inputRate<8000||inputRate>192000
       ||samples.length<1||samples.length>inputRate*MAX_SECONDS)throw new Error("Invalid recording");
    const count=Math.floor(samples.length*RATE/inputRate);
    if(count<1||count>RATE*MAX_SECONDS)throw new Error("Invalid recording length");
    const buffer=new ArrayBuffer(44+count*2), d=new DataView(buffer);
    const tag=(offset,s)=>{for(let i=0;i<s.length;i++)d.setUint8(offset+i,s.charCodeAt(i));};
    tag(0,"RIFF");d.setUint32(4,36+count*2,true);tag(8,"WAVE");tag(12,"fmt ");
    d.setUint32(16,16,true);d.setUint16(20,1,true);d.setUint16(22,1,true);
    d.setUint32(24,RATE,true);d.setUint32(28,RATE*2,true);
    d.setUint16(32,2,true);d.setUint16(34,16,true);tag(36,"data");d.setUint32(40,count*2,true);
    const ratio=inputRate/RATE;
    for(let i=0;i<count;i++){
        let value;
        if(ratio>=1){
            // Fractionally weighted box filter suppresses some aliasing on downsampling.
            const start=i*ratio,end=(i+1)*ratio;
            let sum=0;
            for(let j=Math.floor(start);j<Math.ceil(end);j++){
                const weight=Math.max(0,Math.min(end,j+1)-Math.max(start,j));
                sum+=(samples[Math.min(j,samples.length-1)]||0)*weight;
            }
            value=sum/ratio;
        }else{
            const pos=i*ratio,j=Math.floor(pos),t=pos-j;
            value=samples[j]*(1-t)+samples[Math.min(j+1,samples.length-1)]*t;
        }
        value=Number.isFinite(value)?Math.max(-1,Math.min(1,value)):0;
        d.setInt16(44+i*2,Math.round(value*(value<0?32768:32767)),true);
    }
    return buffer;
}
const exported={wav,RATE,MAX_SECONDS};
if(typeof module!=="undefined"&&module.exports)module.exports=exported;
else root.NightSignalPCM=exported;
})(typeof globalThis!=="undefined"?globalThis:this);

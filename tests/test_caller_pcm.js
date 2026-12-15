"use strict";
const assert=require("node:assert/strict");
const {wav,RATE}=require("../call_console/pcm.js");
for(const rate of [8000,24000,44100,48000,96000]){
    const buffer=wav(new Float32Array(rate).fill(.5),rate),d=new DataView(buffer);
    assert.equal(d.byteLength,44+RATE*2);
    assert.equal(d.getUint32(24,true),RATE);
    assert.equal(d.getUint16(22,true),1);
    assert.equal(d.getUint16(34,true),16);
    assert.equal(d.getUint32(40,true),RATE*2);
    assert.ok(Math.abs(d.getInt16(44,true)-16384)<=1);
}
const clip=new DataView(wav(new Float32Array([-2,2,NaN]),24000));
assert.equal(clip.getInt16(44,true),-32768);
assert.equal(clip.getInt16(46,true),32767);
assert.equal(clip.getInt16(48,true),0);
assert.throws(()=>wav(new Float32Array(0),24000));
assert.throws(()=>wav(new Float32Array(480001),24000));
console.log("PCM serialization and resampling tests passed");

/* AudioWorklet: bounded mono capture. No audible microphone output. */
class NightSignalCapture extends AudioWorkletProcessor {
    constructor(){
        super();
        this.limit=Math.floor(sampleRate*20);
        this.remaining=this.limit;
        this.stopped=false;
        this.port.onmessage=e=>{
            if(e.data==="stop"&&!this.stopped){
                this.stopped=true;this.port.postMessage({done:true});
            }
        };
    }
    process(inputs,outputs){
        for(const channel of outputs[0]||[])channel.fill(0);
        if(this.stopped)return true;
        const input=inputs[0]?.[0];
        if(!input||!input.length)return true;
        const take=Math.min(input.length,this.remaining);
        if(take){
            const chunk=new Float32Array(input.subarray(0,take));
            this.port.postMessage({chunk},[chunk.buffer]);
            this.remaining-=take;
        }
        if(!this.remaining){this.stopped=true;this.port.postMessage({done:true});}
        return true;
    }
}
registerProcessor("night-signal-capture",NightSignalCapture);

"""Bounded private rehearsal: persistent 48 kHz stereo output, independent preparation.

No OBS control or stream activation. Select a dedicated loopback audio device explicitly.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tempfile
import wave

from continuous_rehearsal import rms_db
from playout_journal import PlayoutJournal
from playout_record import RATE, digest, encode, exclusive, inspect, pin_output, record_event
from station_scheduler import load_catalog

BLOCK=960 # 20 ms
MAX_EVENT_BYTES=RATE*601*4


def read_pcm(path):
    frames=inspect(path)
    with wave.open(str(path),"rb") as f:
        raw=f.readframes(frames)
    if len(raw)!=frames*4 or len(raw)>MAX_EVENT_BYTES:
        raise ValueError("Invalid prepared PCM")
    return raw


def decode(source,target,ffmpeg):
    encode(source,target,ffmpeg,timeout=30)


def reserve_pcm(cues,ffmpeg):
    # Decode and verify an approved complete reserve before opening the device.
    cue=min((c for c in cues if c.role=="break"),key=lambda c:c.duration_seconds)
    cue.verify()
    with tempfile.TemporaryDirectory(prefix="night-signal-reserve-") as tmp:
        output=Path(tmp)/"reserve.wav"
        decode(cue.path,output,ffmpeg)
        raw=read_pcm(output)
    cue.verify()
    if abs(len(raw)//4-round(cue.duration_seconds*RATE))>RATE//4:
        raise ValueError("Reserve duration mismatch")
    if len(raw)<BLOCK*4 or not any(rms_db(raw[i:i+RATE*4])>-45 for i in range(0,len(raw),RATE*4)):
        raise ValueError("Reserve audio missing or effectively silent")
    return raw


@dataclass
class Prepared:
    event:object
    pcm:bytes
    done:Event


class Producer:
    """One outstanding event; a device acknowledgement gates journal advancement."""
    def __init__(self,journal,output,ffmpeg):
        self.journal,self.output,self.ffmpeg=journal,Path(output).resolve(),ffmpeg
        self.stop=Event()
        self.ready=Queue(maxsize=1)
        self.failed=Event()
        self.finished=Event()
        self.error=None
        self.thread=Thread(target=self.run,daemon=True)

    def run(self):
        try:
            while not self.stop.is_set():
                event=self.journal.next_event()
                info=record_event(self.journal,event,self.output,ffmpeg=self.ffmpeg,encoder=decode)
                path=self.output/f"{event.sequence:012d}"/"audio.wav"
                raw=read_pcm(path)
                if digest(path)!=info["audio_sha256"]:
                    raise ValueError("Prepared audio changed")
                if self.stop.is_set():return
                item=Prepared(event,raw,Event())
                self.ready.put_nowait(item)
                while not item.done.wait(.1):
                    if self.stop.is_set():return
                # Commit only once the complete event has been accepted by output.
                self.journal.acknowledge(event)
        except Exception as exc:
            self.error=type(exc).__name__
            self.failed.set()
        finally:self.finished.set()


class Pump:
    """Device-clocked output. No model, FFmpeg, journal or network work here."""
    def __init__(self,reserve,ready):
        if not isinstance(reserve,bytes) or len(reserve)<BLOCK*4 or len(reserve)%4:
            raise ValueError("Invalid reserve")
        self.reserve,self.ready=reserve,ready
        self.reserve_pos=0
        self.item=None
        self.pos=0
        self.frames=0
        self.reserve_frames=0
        self.events=0
        self.underflows=0

    def reserve_block(self,size):
        out=bytearray()
        while len(out)<size:
            n=min(size-len(out),len(self.reserve)-self.reserve_pos)
            out.extend(self.reserve[self.reserve_pos:self.reserve_pos+n])
            self.reserve_pos=(self.reserve_pos+n)%len(self.reserve)
        self.reserve_frames+=size//4
        return bytes(out)

    def step(self,write,frames=BLOCK):
        size=frames*4
        if self.item is None:
            try:self.item=self.ready.get_nowait();self.pos=0
            except Empty:pass
        complete=None
        if self.item is None:
            raw=self.reserve_block(size)
        else:
            part=self.item.pcm[self.pos:self.pos+size]
            self.pos+=len(part)
            raw=part
            if self.pos==len(self.item.pcm):
                complete=self.item
                if len(raw)<size:raw+=self.reserve_block(size-len(raw))
        underflow=write(raw)
        self.frames+=frames
        if underflow:self.underflows+=1
        if complete is not None:
            self.item=None
            self.pos=0
            self.events+=1
            complete.done.set()

    def report(self):
        return {"frames":self.frames,"reserve_frames":self.reserve_frames,
                "events_accepted":self.events,"device_underflows":self.underflows}


def rehearse(journal,output,*,device,device_name,seconds,ffmpeg="ffmpeg"):
    if type(seconds) is not int or not 10<=seconds<=3600:
        raise ValueError("Private rehearsal must be 10–3600 seconds")
    import sounddevice as sd
    info=sd.query_devices(device,"output")
    if info["name"]!=device_name or info["max_output_channels"]<2:
        raise ValueError("Explicit device identity mismatch")
    sd.check_output_settings(device=device,channels=2,dtype="int16",samplerate=RATE)
    reserve=reserve_pcm(journal.cues,ffmpeg)
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    with exclusive(journal):
        pin_output(journal,output)
        producer=Producer(journal,output,ffmpeg)
        pump=Pump(reserve,producer.ready)
        producer.thread.start()
        try:
            with sd.RawOutputStream(device=device,samplerate=RATE,channels=2,
                                    dtype="int16",blocksize=BLOCK,latency="high") as stream:
                while pump.frames<seconds*RATE:
                    pump.step(stream.write,min(BLOCK,seconds*RATE-pump.frames))
        finally:
            producer.stop.set()
            producer.thread.join(timeout=40)
            if producer.thread.is_alive():
                # Do not release the journal lease while a worker may still write.
                # Keep this process alive until the bounded decoder has unwound.
                producer.thread.join()
        report=pump.report()
        report.update({"producer_failed":producer.failed.is_set(),
                       "producer_error":producer.error,
                       "requested_seconds":seconds})
        return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal",type=Path,required=True)
    p.add_argument("--queue",type=Path,required=True)
    p.add_argument("--session",required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--device",type=int,required=True)
    p.add_argument("--device-name",required=True)
    p.add_argument("--seconds",type=int,default=1800)
    p.add_argument("--ffmpeg",default="ffmpeg")
    p.add_argument("--confirm-off-air",action="store_true")
    a=p.parse_args(argv)
    if not a.confirm_off_air or a.device<0:
        p.error("Confirm OBS public outputs are disabled; select explicit private device")
    j=PlayoutJournal(a.journal,a.queue,a.session,load_catalog(a.manifest))
    report=rehearse(j,a.output,device=a.device,device_name=a.device_name,seconds=a.seconds,ffmpeg=a.ffmpeg)
    print(json.dumps(report,indent=2))
    return 1 if report["device_underflows"] or report["producer_failed"] else 0


if __name__=="__main__":
    raise SystemExit(main())

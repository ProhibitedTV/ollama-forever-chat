"""Bounded private rehearsal: persistent 48 kHz stereo output, independent preparation.

No OBS control or stream activation. Select a dedicated loopback audio device explicitly.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from queue import Empty, Full, Queue
import os
import sqlite3
import subprocess
from threading import Event, Thread
from time import monotonic,sleep
from presentation import Presentation
from playout_health import Publisher as HealthPublisher
import tempfile
import wave

from continuous_rehearsal import rms_db
from playout_journal import PlayoutJournal
from playout_retention import catch_up,retire
from playout_record import RATE, digest, encode, exclusive, inspect, pin_output, record_event
from station_scheduler import load_catalog

BLOCK=960 # 20 ms
MAX_EVENT_BYTES=RATE*601*4


class ReferenceWriter:
    """Bounded nonblocking handoff to a disk writer, never write disk on device thread."""
    def __init__(self,path,*,blocks=250):
        self.path=Path(path).resolve()
        if self.path.exists():raise FileExistsError(self.path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.queue=Queue(maxsize=blocks)
        self.done=Event()
        self.failed=Event()
        self.frames=0
        self.temp=None
        self.thread=Thread(target=self.run,daemon=True)

    def start(self):
        self.thread.start()

    def submit(self,raw):
        if self.failed.is_set():return
        try:self.queue.put_nowait(raw)
        except Full:self.failed.set()

    def run(self):
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent,prefix=".reference-",suffix=".wav",delete=False) as tmp:
                self.temp=Path(tmp.name)
            with wave.open(str(self.temp),"wb") as out:
                out.setnchannels(2);out.setsampwidth(2);out.setframerate(RATE)
                while not self.done.is_set() or not self.queue.empty():
                    if self.failed.is_set():return
                    try:raw=self.queue.get(timeout=.1)
                    except Empty:continue
                    if not raw or len(raw)%4:raise ValueError("Invalid reference block")
                    out.writeframesraw(raw)
                    self.frames+=len(raw)//4
        except Exception:
            self.failed.set()

    def finish(self,expected_frames):
        self.done.set()
        self.thread.join(timeout=30)
        if self.thread.is_alive():
            self.failed.set()
            # A stuck writer must never publish evidence later.
            return None
        try:
            if self.failed.is_set() or self.frames!=expected_frames or not self.temp:
                return None
            if self.path.exists():return None
            # Exclusive destination creation; no accidental overwrite.
            os.link(self.temp,self.path)
            return {"frames":self.frames,"sha256":digest(self.path)}
        except OSError:
            return None
        finally:
            if self.temp:self.temp.unlink(missing_ok=True)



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
    def __init__(self,journal,output,ffmpeg,keep_event_audio=None):
        self.journal,self.output,self.ffmpeg=journal,Path(output).resolve(),ffmpeg
        self.stop=Event()
        self.ready=Queue(maxsize=1)
        self.failed=Event()
        self.finished=Event()
        self.error=None
        self.retries=0
        self.keep_event_audio=keep_event_audio
        self.retired_audio=0
        self.state="starting"
        self.thread=Thread(target=self.run,daemon=True)

    @staticmethod
    def retryable(exc):
        if isinstance(exc,sqlite3.OperationalError):
            return getattr(exc,"sqlite_errorcode",None) in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED)
        return isinstance(exc,(OSError,subprocess.TimeoutExpired))

    def prepare(self):
        event=self.journal.next_event()
        info=record_event(self.journal,event,self.output,ffmpeg=self.ffmpeg,encoder=decode)
        path=self.output/f"{event.sequence:012d}"/"audio.wav"
        raw=read_pcm(path)
        if digest(path)!=info["audio_sha256"]:
            raise ValueError("Prepared audio changed")
        return Prepared(event,raw,Event())

    def run(self):
        try:
            consecutive=0
            if self.keep_event_audio is not None:
                self.retired_audio+=catch_up(self.journal,self.output,self.keep_event_audio)
            while not self.stop.is_set():
                self.state="preparing"
                try:
                    item=self.prepare()
                except Exception as exc:
                    if not self.retryable(exc) or consecutive>=3:raise
                    consecutive+=1
                    self.retries+=1
                    self.state="retrying"
                    if self.stop.wait(2**(consecutive-1)):return
                    continue
                consecutive=0
                if self.stop.is_set():return
                self.ready.put_nowait(item)
                self.state="awaiting_output"
                while not item.done.wait(.1):
                    if self.stop.is_set():return
                # Do not blindly retry uncertain acknowledgement: an event
                # might already have been committed. Fail closed and retain reserve.
                self.state="acknowledging"
                self.journal.acknowledge(item.event)
                if self.keep_event_audio is not None:
                    self.retired_audio+=retire(self.journal,self.output,item.event.sequence-self.keep_event_audio)
        except Exception as exc:
            self.error=type(exc).__name__
            self.failed.set()
        finally:
            self.state="failed" if self.failed.is_set() else "stopped"
            self.finished.set()


class OutputPresentation:
    """Publish the latest immutable device snapshot off the audio thread.

    Never refresh a stalled output's heartbeat. A failed publisher is not
    allowed to interrupt the audio device.
    """
    def __init__(self,path,pump,*,clock=monotonic):
        self.writer=Presentation(path)
        self.pump,self.clock=pump,clock
        self.stop=Event()
        self.failed=Event()
        self.last=None
        self.thread=Thread(target=self.run,daemon=True)

    def publish_once(self):
        current=self.pump.presentation
        if current is None or current==self.last:return False
        frame,stamp,phase,sequence,duration,elapsed=current
        if self.clock()-stamp>2:return False
        self.writer.write(phase,sequence,duration,elapsed)
        self.last=current
        return True

    def run(self):
        try:
            while not self.stop.is_set():
                self.publish_once()
                self.stop.wait(.2)
        except Exception:
            self.failed.set()

    def start(self):
        self.writer.write("preparing")
        self.thread.start()

    def close(self,success):
        self.stop.set()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            self.failed.set()
            return
        try:self.writer.write("stopped" if success and not self.failed.is_set() else "failed")
        except Exception:self.failed.set()


class Pump:
    """Device-clocked output. No model, FFmpeg, journal or network work here."""
    def __init__(self,reserve,ready,reference=None):
        if not isinstance(reserve,bytes) or len(reserve)<BLOCK*4 or len(reserve)%4:
            raise ValueError("Invalid reserve")
        self.reserve,self.ready=reserve,ready
        self.reference=reference
        self.reserve_pos=0
        self.item=None
        self.pos=0
        self.frames=0
        self.reserve_frames=0
        self.events=0
        self.underflows=0
        self.speech_blocked=False
        self.presentation=None
        self.health_snapshot=None
        self.device_errors=0
        self.replayed_frames=0
        self.reconnect_wait_seconds=0.0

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
        if self.item is None and not self.speech_blocked:
            try:self.item=self.ready.get_nowait();self.pos=0
            except Empty:pass
        previous_pos=self.pos
        previous_reserve_pos=self.reserve_pos
        previous_reserve_frames=self.reserve_frames
        complete=None
        if self.item is None or self.speech_blocked:
            phase,sequence,duration,elapsed=("reserve",None,len(self.reserve)//4/RATE,self.reserve_pos//4/RATE)
            raw=self.reserve_block(size)
        else:
            event=self.item.event
            phase=getattr(event,"kind","speech")
            sequence=getattr(event,"sequence",0)
            duration=len(self.item.pcm)//4/RATE
            elapsed=self.pos//4/RATE
            part=self.item.pcm[self.pos:self.pos+size]
            self.pos+=len(part)
            raw=part
            if self.pos==len(self.item.pcm):
                complete=self.item
                if len(raw)<size:raw+=self.reserve_block(size-len(raw))
        try:
            underflow=write(raw)
        except Exception:
            # The failed block has uncertain device delivery. Do not count it
            # or advance either source cursor; retain the unacknowledged item.
            self.pos=previous_pos
            self.reserve_pos=previous_reserve_pos
            self.reserve_frames=previous_reserve_frames
            raise
        if self.reference:self.reference.submit(raw)
        self.frames+=frames
        if underflow:
            self.underflows+=1
            # PortAudio accepted the write but reported uncertain delivery.
            # Keep the selected event pending; reserve only until process exit.
            self.speech_blocked=True
        # Only a successful write produces a snapshot. The first frame of a
        # mixed boundary block determines its phase (at most 20 ms ambiguity).
        self.presentation=(self.frames,monotonic(),phase,sequence,duration,elapsed)
        if complete is not None and not self.speech_blocked:
            self.item=None
            self.pos=0
            self.events+=1
            complete.done.set()
        self.health_snapshot=(self.frames,monotonic(),phase,self.reserve_frames,self.events,self.underflows)

    def interrupt(self):
        """Replay an interrupted event from its beginning after device recovery."""
        self.device_errors+=1
        if self.item is not None and not self.speech_blocked:
            self.replayed_frames+=self.pos//4
            self.pos=0

    def report(self):
        return {"frames":self.frames,"reserve_frames":self.reserve_frames,
                "events_accepted":self.events,"device_underflows":self.underflows,
                "partial_event_frames":self.pos//4 if self.item is not None else 0,
                "device_errors":self.device_errors,"replayed_frames":self.replayed_frames,
                "programming_blocked_after_underflow":self.speech_blocked,
                "reconnect_wait_seconds":round(self.reconnect_wait_seconds,3)}


def run_output(pump,open_stream,target_frames,device_error,*,wait=sleep,clock=monotonic,max_reconnects=3):
    """Retry a disconnected device, not the journal, within a bounded budget.

    An interruption invalidates gap-free acceptance even if reopening succeeds.
    The reference is concatenated submitted PCM, not a wall-clock outage trace.
    """
    if type(max_reconnects) is not int or not 0<=max_reconnects<=5:
        raise ValueError("Invalid reconnect budget")
    while pump.frames<target_frames:
        try:
            with open_stream() as stream:
                while pump.frames<target_frames:
                    pump.step(stream.write,min(BLOCK,target_frames-pump.frames))
            return
        except device_error:
            pump.interrupt()
            if pump.device_errors>max_reconnects or pump.frames>=target_frames:
                raise
            started=clock()
            wait(2**(pump.device_errors-1))
            pump.reconnect_wait_seconds+=max(0,clock()-started)


def rehearse(journal,output,*,device,device_name,seconds,ffmpeg="ffmpeg",reference_path=None,presentation_path=None,health_path=None,keep_event_audio=None):
    if type(seconds) is not int or not 10<=seconds<=3600:
        raise ValueError("Private rehearsal must be 10–3600 seconds")
    if keep_event_audio is not None and (type(keep_event_audio) is not int or not 1<=keep_event_audio<=10000 or reference_path is not None):
        raise ValueError("Retention requires 1–10000 events and cannot be combined with reference capture")
    import sounddevice as sd
    def open_stream():
        info=sd.query_devices(device,"output")
        if info["name"]!=device_name or info["max_output_channels"]<2:
            raise ValueError("Explicit device identity mismatch")
        sd.check_output_settings(device=device,channels=2,dtype="int16",samplerate=RATE)
        return sd.RawOutputStream(device=device,samplerate=RATE,channels=2,
                                  dtype="int16",blocksize=BLOCK,latency="high")
    reserve=reserve_pcm(journal.cues,ffmpeg)
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    with exclusive(journal):
        pin_output(journal,output)
        producer=Producer(journal,output,ffmpeg,keep_event_audio)
        reference=ReferenceWriter(reference_path) if reference_path else None
        pump=Pump(reserve,producer.ready,reference)
        presentation=OutputPresentation(presentation_path,pump) if presentation_path else None
        health=HealthPublisher(health_path,pump,producer) if health_path else None
        if presentation:presentation.start()
        if reference:reference.start()
        if health:health.start()
        producer.thread.start()
        evidence=None
        completed=False
        try:
            run_output(pump,open_stream,seconds*RATE,sd.PortAudioError)
            completed=True
        finally:
            producer.stop.set()
            if reference:evidence=reference.finish(pump.frames)
            producer.thread.join(timeout=40)
            if producer.thread.is_alive():
                # Do not release the journal lease while a worker may still write.
                # Keep this process alive until the bounded decoder has unwound.
                producer.thread.join()
            success=completed and not pump.device_errors and not pump.underflows and not producer.failed.is_set() and (reference is None or evidence is not None)
            if health:health.close(success)
            if presentation:presentation.close(success)
        report=pump.report()
        report.update({"producer_failed":producer.failed.is_set(),
                       "producer_error":producer.error,
                       "preparation_retries":producer.retries,
                       "retired_event_audio":producer.retired_audio,
                       "health_failed":health is not None and health.failed.is_set(),
                       "requested_seconds":seconds,
                       "reference":evidence,
                       "reference_failed":reference is not None and evidence is None,
                       "presentation_failed":presentation is not None and presentation.failed.is_set()})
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
    p.add_argument("--reference",type=Path,help="New WAV capturing exactly the submitted device PCM")
    p.add_argument("--presentation-health",type=Path,help="Dedicated device-phase overlay snapshot")
    p.add_argument("--playout-health",type=Path,help="Dedicated private playout health JSON")
    p.add_argument("--keep-event-audio",type=int,help="Opt-in rolling retention of acknowledged event WAVs")
    p.add_argument("--complete-topic-turns",type=int,help="Require all turns in each topic before playout")
    a=p.parse_args(argv)
    if not a.confirm_off_air or a.device<0:
        p.error("Confirm OBS public outputs are disabled; select explicit private device")
    j=PlayoutJournal(a.journal,a.queue,a.session,load_catalog(a.manifest),**({"turns_per_segment":a.complete_topic_turns,"complete_segments":True} if a.complete_topic_turns is not None else {}))
    report=rehearse(j,a.output,device=a.device,device_name=a.device_name,seconds=a.seconds,ffmpeg=a.ffmpeg,reference_path=a.reference,presentation_path=a.presentation_health,health_path=a.playout_health,keep_event_audio=a.keep_event_audio)
    print(json.dumps(report,indent=2))
    return 1 if report["device_errors"] or report["device_underflows"] or report["producer_failed"] or report["reference_failed"] or report["presentation_failed"] or report["health_failed"] else 0


if __name__=="__main__":
    raise SystemExit(main())

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from session_store import SessionStore
from station_local import plan,read_config
from station_supervisor import load_config,rehearsal_result,Child,Spec


class LocalStationTests(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name)
        db=root/"session.sqlite3"
        session=SessionStore(db).create("a","b","test").id
        model=root/"model";model.mkdir()
        ffmpeg=root/"ffmpeg";ffmpeg.write_bytes(b"fixture")
        cue=root/"music.wav";cue.write_bytes(b"fixture")
        manifest=root/"catalog.json"
        manifest.write_text(json.dumps({"schema":1,"cues":[dict(id="break",role="break",
            path=cue.name,sha256=hashlib.sha256(cue.read_bytes()).hexdigest(),duration_seconds=2,
            provenance="fixture",review_status="approved")]}))
        self.root=root
        self.d=dict(schema="night-signal-local-v1",workspace=str(root),database=str(db),
            session=session,tts_model=str(model),music_catalog=str(manifest),
            audio_device=1,audio_device_name="private cable",ffmpeg=str(ffmpeg),seconds=10)
        self.disk=patch("station_local.shutil.disk_usage",return_value=type("Disk",(),{"free":30*1024**3})())
        self.disk.start();self.addCleanup(self.disk.stop)

    def test_plan_one_queue_and_no_writes(self):
        before=set(self.root.iterdir())
        p=plan(self.d)
        self.assertEqual(set(self.root.iterdir()),before)
        services={s["role"]:s["args"] for s in p["manifest"]["services"]}
        for role in ("playout","dashboard"):
            self.assertEqual(services[role][services[role].index("--queue")+1],str(p["queue"]))
        self.assertEqual(set(services),{"hosts","tts","presentation","dashboard","playout"})
        file=self.root/"services.json";file.write_text(json.dumps(p["manifest"]))
        self.assertEqual(len(load_config(file)),5)

    def test_kokoro_plan_routes_the_same_isolated_queue_to_each_consumer(self):
        from audio_spool import AudioProfile
        from audio_mastering import PROFILE
        from speech_backend import KOKORO_FILES,make_speech
        model=Path(self.d["tts_model"])
        for file in KOKORO_FILES:
            (model/file).write_bytes(file.encode())
        original=plan(self.d)["queue"]
        selected=plan(dict(self.d,tts_backend="kokoro"))
        services={spec["role"]:spec["args"] for spec in selected["manifest"]["services"]}
        tts=services["tts"]
        for name,value in (("backend","kokoro"),("device","cpu"),("language","en-us"),
                           ("voice-a","am_michael"),("voice-b","am_fenrir")):
            self.assertEqual(tts[tts.index("--"+name)+1],value)
        profile=AudioProfile(make_speech("kokoro",model,"cpu","en-us").identity+":"+PROFILE,
                             "am_michael","am_fenrir")
        self.assertEqual(selected["queue"],original.parent/profile.key)
        self.assertNotEqual(selected["queue"],original)
        for role,key in (("hosts","--playout-queue"),("playout","--queue"),("dashboard","--queue")):
            args=services[role]
            self.assertEqual(args[args.index(key)+1],str(selected["queue"]))
        for invalid in ({"tts_device":"cuda:0"},{"voice_a":"Ryan"},{"voice_a":"am_fenrir"}):
            with self.assertRaises(ValueError):
                plan(dict(self.d,tts_backend="kokoro",**invalid))

    def test_reject_wrong_session_and_disk_budget(self):
        with self.assertRaises(ValueError):plan(dict(self.d,session="absent"))
        with self.assertRaises(ValueError):plan(dict(self.d,minimum_free_gib=31))

    def test_mailbox_secrets_not_in_manifest(self):
        whisper=self.root/"whisper";whisper.mkdir();(whisper/"model.bin").write_bytes(b"fixture")
        d=dict(self.d,mailbox=dict(moderator_model="moderator",whisper_model_dir=str(whisper)))
        with self.assertRaises(ValueError):plan(d,environ={})
        env={"NIGHT_SIGNAL_HOST_KEY":"H"*32,"NIGHT_SIGNAL_CALLER_INVITE":"I"*32}
        p=plan(d,environ=env)
        self.assertNotIn("H"*32,json.dumps(p["manifest"]))
        hosts=next(s for s in p["manifest"]["services"] if s["role"]=="hosts")
        self.assertIn("--caller-voicemail",hosts["args"])

    def test_finite_rehearsal_terminates_other_roles(self):
        a,b=Child(Spec("playout",())),Child(Spec("hosts",()))
        self.assertIsNone(rehearsal_result([a,b]))
        a.state="stopped"
        b.state="running"
        self.assertEqual(rehearsal_result([a,b]),0)
        b.state="failed"
        self.assertEqual(rehearsal_result([a,b]),1)
        a.state="exhausted"
        self.assertEqual(rehearsal_result([a,b]),1)


    def test_source_inside_writable_tree_rejected(self):
        state=self.root/"state"
        state.mkdir()
        db=state/"session.sqlite3"
        session=SessionStore(db).create("a","b","test").id
        with self.assertRaisesRegex(ValueError,"overlaps"):
            plan(dict(self.d,database=str(db),session=session))
        model=self.root/"audio"/"weights"
        model.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError,"overlaps"):
            plan(dict(self.d,tts_model=str(model)))

    def test_database_volume_low_space_rejected(self):
        from types import SimpleNamespace
        with patch("station_local.shutil.disk_usage",side_effect=[
                SimpleNamespace(free=30*1024**3),SimpleNamespace(free=1*1024**3)]):
            with self.assertRaisesRegex(ValueError,"disk space"):plan(self.d)

    def test_runtime_directory_collision_and_bad_device_rejected(self):
        (self.root/"playout").write_bytes(b"existing file")
        with self.assertRaisesRegex(ValueError,"directory is a file"):plan(self.d)
        (self.root/"playout").unlink()
        for value in ("auto","--device","cuda:foo"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                plan(dict(self.d,tts_device=value))


    def test_runtime_storage_policy(self):
        from station_supervisor import disk_safe
        from types import SimpleNamespace
        result=plan(dict(self.d,keep_event_audio=32))
        player=next(s for s in result["manifest"]["services"] if s["role"]=="playout")
        self.assertEqual(player["args"][-2:],["--keep-event-audio","32"])
        self.assertEqual(result["minimum_free_gib"],10)
        self.assertIn(self.root.resolve(),result["disk_paths"])
        with self.assertRaises(ValueError):plan(dict(self.d,keep_event_audio=0))
        with patch("station_supervisor.shutil.disk_usage",return_value=SimpleNamespace(free=1)):
            self.assertFalse(disk_safe([self.root],10))
        with patch("station_supervisor.shutil.disk_usage",side_effect=OSError):
            self.assertFalse(disk_safe([self.root],10))


    def test_hosts_share_backpressure_journal_and_queue(self):
        result=plan(dict(self.d,max_ahead_turns=8))
        roles={s["role"]:s["args"] for s in result["manifest"]["services"]}
        h,p=roles["hosts"],roles["playout"]
        self.assertEqual(h[h.index("--playout-journal")+1],p[p.index("--journal")+1])
        self.assertEqual(h[h.index("--playout-queue")+1],p[p.index("--queue")+1])
        self.assertEqual(h[h.index("--max-ahead-turns")+1],"8")
        with self.assertRaises(ValueError):plan(dict(self.d,max_ahead_turns=2))


    def test_existing_checkpoint_preflight_is_read_only(self):
        from playout_journal import PlayoutJournal
        from station_scheduler import load_catalog
        from playout_record import pin_output
        p=plan(self.d)
        for k in ("queue","state","output"):p[k].mkdir(parents=True)
        journal=PlayoutJournal(p["state"]/"playout.sqlite3",p["queue"],self.d["session"],load_catalog(self.d["music_catalog"]))
        pin_output(journal,p["output"])
        event=journal.next_event()
        before=journal.database.read_bytes()
        resumed=plan(self.d)
        self.assertEqual(resumed["resume_checkpoint"]["cursor"],0)
        self.assertEqual(resumed["resume_checkpoint"]["pending"],journal.event_data(event))
        self.assertEqual(journal.database.read_bytes(),before)
        # A voice change implies a different queue. Even if it exists, the
        # original journal must reject the incompatible profile.
        from audio_spool import AudioProfile
        from audio_mastering import PROFILE
        from qwen_voice import QwenVoice
        q=p["queue"].parent/AudioProfile(QwenVoice(self.d["tts_model"]).identity+":"+PROFILE,"Ryan","Vivian").key
        q.mkdir()
        with self.assertRaisesRegex(ValueError,"different session, queue or configuration"):
            plan(dict(self.d,voice_b="Vivian"))
        self.assertEqual(journal.database.read_bytes(),before)

    def test_orphaned_playout_output_without_journal_rejected(self):
        p=plan(self.d)
        p["output"].mkdir()
        (p["output"]/"unrelated.txt").write_text("do not overwrite")
        with self.assertRaisesRegex(ValueError,"no journal"):plan(self.d)
        self.assertTrue((p["output"]/"unrelated.txt").is_file())

    def test_resume_refuses_lost_output_directory(self):
        from playout_journal import PlayoutJournal
        from station_scheduler import load_catalog
        from playout_record import pin_output
        p=plan(self.d)
        for k in ("queue","state","output"):p[k].mkdir(parents=True)
        j=PlayoutJournal(p["state"]/"playout.sqlite3",p["queue"],self.d["session"],load_catalog(self.d["music_catalog"]))
        pin_output(j,p["output"])
        p["output"].rmdir()
        with self.assertRaisesRegex(ValueError,"recording directory missing"):plan(self.d)


    def test_research_is_default_and_optional_feed_worker(self):
        p=plan(self.d)
        hosts=next(s for s in p["manifest"]["services"] if s["role"]=="hosts")
        self.assertIn("--research",hosts["args"])
        from programming import Program,Host
        db=SessionStore(self.d["database"])
        session=db.create("host-model","other","seed",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("fallback",))).id
        self.d["session"]=session
        default=plan(self.d)
        self.assertIn("host-model",next(s for s in default["manifest"]["services"] if s["role"]=="research")["args"])
        p=plan(dict(self.d,research={"moderator_model":"local-review","interval":900}))
        roles={s["role"]:s["args"] for s in p["manifest"]["services"]}
        self.assertIn("research",roles)
        self.assertIn("local-review",roles["research"])
        offline=plan(dict(self.d,research={"offline_only":True}))
        self.assertNotIn("research",{s["role"] for s in offline["manifest"]["services"]})
        p=plan(dict(self.d,research=False))
        self.assertNotIn("--research",next(s for s in p["manifest"]["services"] if s["role"]=="hosts")["args"])


    def test_old_contaminated_transcript_blocks_read_only_launch(self):
        from programming import Program,Host
        db=SessionStore(self.d["database"])
        s=db.create("a","b","seed",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("topic",)))
        db.append(s.id,0,"A clean contribution.")
        # Simulate dialogue persisted by the previous build, bypassing new guard.
        with db.connect() as conn:
            conn.execute("UPDATE turns SET text=? WHERE session_id=? AND number=0",
                         ("A light. Grant: A plane.",s.id))
        before=db.path.read_bytes()
        with self.assertRaisesRegex(ValueError,"speaker validation at turn 0"):
            plan(dict(self.d,session=s.id))
        self.assertEqual(db.path.read_bytes(),before)


    def test_old_overlong_transcript_blocks_read_only_launch(self):
        from programming import Program,Host
        db=SessionStore(self.d["database"])
        s=db.create("a","b","seed",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("topic",)))
        db.append(s.id,0,"A clean contribution.")
        with db.connect() as conn:
            conn.execute("UPDATE turns SET text=? WHERE session_id=? AND number=0",
                         ("word "*227,s.id))
        before=db.path.read_bytes()
        with self.assertRaisesRegex(ValueError,"speech budget at turn 0"):
            plan(dict(self.d,session=s.id))
        self.assertEqual(db.path.read_bytes(),before)

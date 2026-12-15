import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from visual.run_environment_review import (CAMERAS, build_steps, digest, execute)


class EnvironmentReviewTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.source=self.root/"source studio.blend"
        self.source.write_bytes(b"synthetic source")
        self.output=self.root/"review results"
        self.commands=[]

    def fake_runner(self,argv,**kwargs):
        self.commands.append(argv)
        source=Path(argv[3])
        script=Path(argv[7]).name
        args=argv[argv.index("--")+1:]
        output=Path(args[args.index("--output")+1])
        if script=="render_studio_review.py":
            output.mkdir()
            shots=[]
            for cam in CAMERAS:
                path=output/(cam+".png")
                # Header-only fixture. This is not a rendered or decodable image.
                path.write_bytes(b"\x89PNG\r\n\x1a\n"+struct.pack(">I",13)+b"IHDR"+struct.pack(">II",1920,1080))
                shots.append({"camera":cam,"path":path.name,"sha256":digest(path),"matrix":[[1,0],[0,1]]})
            (output/"review.json").write_text(json.dumps({
                "schema":1,"source_sha256":digest(source),"resolution":[1920,1080],
                "frame":1,"engine":"CYCLES","cycles_samples":32,"exposure":0,
                "cycles_device":{"backend":args[args.index("--cycles-device")+1],
                    "devices":["fixture GPU"] if args[args.index("--cycles-device")+1]!="CPU" else []},
                "view_transform":"AgX","blender":"fixture","shots":shots,
                **({"neon":{"intensity":.72}} if source.name=="06_neon.blend" else {})}))
        elif script=="audit_scene_integrity.py":
            output.write_text(json.dumps({"schema":1,"source_sha256":digest(source),
                "roots":["HOST_ELIAS","HOST_GRANT"],"signatures":{"rig":{"type":"ARMATURE"}},
                "samples":[{"frame":1}],"frame_range":[1,10],"markers":[],
                "external_assets":{"missing":[]},"protected_armature_count":2,"protected_mesh_count":2}))
        else:
            output.write_bytes(script.encode())
            if "--report" in args:
                Path(args[args.index("--report")+1]).write_text("{}")
        return SimpleNamespace(returncode=0)

    def test_plan_uses_optional_stages_and_preserves_paths(self):
        steps,final=build_steps("Blender.exe",self.source,self.output,optics=True,glass=True)
        self.assertEqual(len(steps),8)
        self.assertEqual(final.name,"06_neon.blend")
        self.assertEqual(steps[-3][1][steps[-3][1].index("--intensity")+1],"0.72")
        self.assertIn("--glass",steps[1][1])
        self.assertEqual(steps[-2][1][3],str(self.source))
        self.assertEqual(steps[-1][1][3],str(final))
        self.assertIn("--disable-autoexec",steps[0][1])

    def test_success(self):
        report=execute("blender",self.source,self.output,runner=self.fake_runner)
        self.assertEqual(len(self.commands),7)
        self.assertEqual(report["neon_verified"],{"intensity":.72})
        self.assertTrue((self.output/"completed.json").exists())
        self.assertEqual(report["visual_acceptance"],"pending human inspection")
        self.assertEqual(self.source.read_bytes(),b"synthetic source")

    def test_optix_review(self):
        result=execute("blender",self.source,self.output,cycles_device="OPTIX",runner=self.fake_runner)
        self.assertEqual(result["review_settings"]["cycles_device"],"OPTIX")
        self.assertIn("OPTIX",self.commands[-1])

    def test_gpu_fallback_rejected(self):
        def runner(argv,**kwargs):
            result=self.fake_runner(argv,**kwargs)
            args=argv[argv.index("--")+1:]
            output=Path(args[args.index("--output")+1])
            if output.name=="review_after":
                p=output/"review.json"
                data=json.loads(p.read_text())
                data["cycles_device"]={"backend":"CPU","devices":[]}
                p.write_text(json.dumps(data))
            return result
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,cycles_device="OPTIX",runner=runner)
        self.assertFalse((self.output/"completed.json").exists())

    def test_no_neon(self):
        report=execute("blender",self.source,self.output,neon_intensity=None,runner=self.fake_runner)
        self.assertEqual(report["final_blend"],"04_closeups.blend")
        self.assertIsNone(report["neon_verified"])

    def test_invalid_neon_level(self):
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,neon_intensity=1.1,runner=self.fake_runner)
        self.assertFalse(self.output.exists())

    def test_missing_neon_evidence_rejected(self):
        def runner(argv,**kwargs):
            result=self.fake_runner(argv,**kwargs)
            args=argv[argv.index("--")+1:]
            output=Path(args[args.index("--output")+1])
            if output.name=="review_after":
                p=output/"review.json"
                data=json.loads(p.read_text())
                del data["neon"]
                p.write_text(json.dumps(data))
            return result
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,runner=runner)
        self.assertFalse((self.output/"completed.json").exists())

    def test_rig_audit_runs_before_render(self):
        report=execute("blender",self.source,self.output,require_rigs=True,
                       rig_roots=("Elias Rig","Grant Rig"),audit_frames=(1,8),runner=self.fake_runner)
        self.assertTrue(report["character_integrity"]["passed"])
        self.assertEqual(Path(self.commands[0][7]).name,"audit_scene_integrity.py")
        self.assertIn("Elias Rig",self.commands[0])
        self.assertEqual(Path(self.commands[-3][7]).name,"audit_scene_integrity.py")

    def test_rig_change_stops_before_render(self):
        def runner(argv,**kwargs):
            result=self.fake_runner(argv,**kwargs)
            args=argv[argv.index("--")+1:]
            output=Path(args[args.index("--output")+1])
            if output.name=="integrity_after.json":
                data=json.loads(output.read_text())
                data["signatures"]["rig"]["type"]="EMPTY"
                output.write_text(json.dumps(data))
            return result
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,require_rigs=True,runner=runner)
        self.assertFalse((self.output/"review_before").exists())
        self.assertFalse((self.output/"completed.json").exists())

    def test_wrong_scene_audit_rejected(self):
        def runner(argv,**kwargs):
            result=self.fake_runner(argv,**kwargs)
            args=argv[argv.index("--")+1:]
            output=Path(args[args.index("--output")+1])
            if output.name=="integrity_after.json":
                data=json.loads(output.read_text())
                data["source_sha256"]="wrong"
                output.write_text(json.dumps(data))
            return result
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,require_rigs=True,runner=runner)
        self.assertFalse((self.output/"completed.json").exists())

    def test_failed_stage_stops(self):
        def runner(argv,**kwargs):
            self.commands.append(argv)
            return SimpleNamespace(returncode=1)
        with self.assertRaises(RuntimeError):
            execute("blender",self.source,self.output,runner=runner)
        self.assertEqual(len(self.commands),1)
        self.assertFalse((self.output/"completed.json").exists())
        self.assertTrue((self.output/"01_midnight.log").exists())

    def test_missing_outputs_stop(self):
        with self.assertRaises(RuntimeError):
            execute("blender",self.source,self.output,runner=lambda *a,**k:SimpleNamespace(returncode=0))
        self.assertFalse((self.output/"completed.json").exists())

    def test_changed_camera_rejected(self):
        def runner(argv,**kwargs):
            result=self.fake_runner(argv,**kwargs)
            args=argv[argv.index("--")+1:]
            output=Path(args[args.index("--output")+1])
            if output.name=="review_after":
                p=output/"review.json"
                data=json.loads(p.read_text())
                data["shots"][0]["matrix"]=[[2,0],[0,1]]
                p.write_text(json.dumps(data))
            return result
        with self.assertRaises(ValueError):
            execute("blender",self.source,self.output,runner=runner)
        self.assertFalse((self.output/"completed.json").exists())

    def test_existing_directory_refused(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            execute("blender",self.source,self.output,runner=self.fake_runner)
        self.assertEqual(self.commands,[])


    def test_operator_detail_optional_stage(self):
        result=execute("blender",self.source,self.output,operator_detail=True,runner=self.fake_runner)
        self.assertTrue(result["operator_detail_requested"])
        self.assertIn("04b_operator", [s["stage"] for s in result["stages"]])
        self.assertEqual(result["final_blend"],"06_neon.blend")
        self.assertTrue((self.output/"04b_operator.json").exists())

    def test_console_layout_dimensions_and_orientation(self):
        from visual.studio_console_layout import strips,connector_centers,validate
        validate()
        channels=strips()
        self.assertEqual(len(channels),10)
        self.assertEqual([s.label for s in channels[:3]],["ELIAS","GRANT","MAIL"])
        self.assertTrue(all(s.fader_y>-.642 for s in channels))
        self.assertEqual(sum(s.master for s in channels),2)
        self.assertEqual(len(connector_centers()),9)


    def test_archive_detail_includes_operator_stage(self):
        result=execute("blender",self.source,self.output,archive_detail=True,runner=self.fake_runner)
        stages=[s["stage"] for s in result["stages"]]
        self.assertLess(stages.index("04b_operator"),stages.index("04c_archive"))
        self.assertTrue(result["archive_detail_requested"])
        self.assertTrue((self.output/"04c_archive.json").exists())

    def test_archival_geometry(self):
        from visual.studio_archive_layout import validate,reel_faces,tape_route,patch_route
        validate()
        verts,faces=reel_faces(.93,2.248,1.16)
        self.assertEqual(len(verts),96)
        self.assertEqual(len(faces),48)
        self.assertTrue(all(len(f)==4 for f in faces))
        self.assertTrue(all((x-.93)**2+(z-1.16)**2>.046**2 for x,y,z in verts))
        self.assertEqual(len(tape_route()),8)
        self.assertLess(patch_route(-.312,0)[-1][2],.91)

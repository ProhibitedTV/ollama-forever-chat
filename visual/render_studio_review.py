"""Render a locked four-camera review from an existing studio; never save the blend."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

import bpy

CAMERAS=("CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--frame",type=int,default=1)
    p.add_argument("--engine",choices=("CYCLES","BLENDER_EEVEE_NEXT"),default="CYCLES")
    p.add_argument("--scale",type=int,choices=(50,100),default=100)
    p.add_argument("--samples",type=int,default=32)
    p.add_argument("--cycles-device",choices=("CPU","OPTIX","CUDA"),default="CPU")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or not 1<=a.samples<=256:
        raise ValueError("Open saved blend and use 1-256 samples")
    scene=bpy.context.scene
    if not scene.frame_start<=a.frame<=scene.frame_end:
        raise ValueError("Review frame outside timeline")
    if any(n not in scene.objects or scene.objects[n].type!="CAMERA" for n in CAMERAS):
        raise ValueError("Missing locked camera")
    source=Path(bpy.data.filepath)
    a.output.mkdir(parents=True,exist_ok=False)
    scene.frame_set(a.frame)
    # Timeline markers would otherwise switch camera during render.
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
    scene.render.engine=a.engine
    device_report=None
    if a.engine=="CYCLES":
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from cycles_device import configure
        preferences=bpy.context.preferences.addons["cycles"].preferences
        device_report=configure(scene,preferences,a.cycles_device)
        scene.cycles.samples=a.samples
    elif a.cycles_device!="CPU":
        raise ValueError("Cycles device options apply only to Cycles")
    scene.render.resolution_x=1920
    scene.render.resolution_y=1080
    scene.render.resolution_percentage=a.scale
    scene.render.image_settings.file_format="PNG"
    scene.render.use_file_extension=True
    with source.open("rb") as f:
        source_digest=hashlib.file_digest(f,"sha256").hexdigest()
    report={"schema":1,"source":str(source.resolve()),
            "source_sha256":source_digest,
            "engine":a.engine,"blender":bpy.app.version_string,"frame":a.frame,
            "resolution":[1920*a.scale//100,1080*a.scale//100],
            "cycles_samples":a.samples if a.engine=="CYCLES" else None,
            "cycles_device":device_report,
            "exposure":scene.view_settings.exposure,"view_transform":scene.view_settings.view_transform,
            "shots":[]}
    if scene.get("neon_branding_version") == 1:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from refine_neon import verify_level
        bpy.context.view_layer.update()
        report["neon"]=verify_level(scene)
    for name in CAMERAS:
        scene.camera=scene.objects[name]
        path=a.output/(name+".png")
        scene.render.filepath=str(path.resolve())
        t=monotonic()
        bpy.ops.render.render(write_still=True)
        elapsed=monotonic()-t
        if not path.is_file() or path.stat().st_size==0:
            raise RuntimeError("Missing render "+name)
        with path.open("rb") as f:
            digest=hashlib.file_digest(f,"sha256").hexdigest()
        report["shots"].append({"camera":name,"path":path.name,"sha256":digest,
                                "render_seconds":round(elapsed,3),
                                "matrix":[list(row) for row in scene.camera.matrix_world]})
    (a.output/"review.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report))


if __name__=="__main__":
    main()

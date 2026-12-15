"""Apply private rehearsal direction to a separately rigged Blender studio."""
import argparse
import json
from pathlib import Path
import sys

import bpy

HOSTS=("ELIAS","GRANT")


def validate(scene, plan, bindings):
    if plan.get("schema") != 1 or plan.get("fps") != 30:
        raise ValueError("Unsupported direction plan")
    frames=plan["frames"]
    if not frames or len(frames) != plan["frame_end"] or len(frames)>54000:
        raise ValueError("Invalid plan length")
    resolved={}
    for name in HOSTS:
        spec=bindings[name]
        obj=bpy.data.objects[spec["face_object"]]
        keys=obj.data.shape_keys.key_blocks
        jaw, blink=keys[spec["jaw_shape"]], keys[spec["blink_shape"]]
        if jaw==blink:
            raise ValueError("Jaw and blink shapes must differ")
        head=bpy.data.objects[spec["head_control"]]
        if head.type != "EMPTY" or head.rotation_mode != "XYZ":
            raise ValueError("Head control must be a dedicated XYZ Euler empty")
        resolved[name]=(jaw,blink,head,head.rotation_euler.copy())
    if resolved["ELIAS"][0]==resolved["GRANT"][0] or resolved["ELIAS"][2]==resolved["GRANT"][2]:
        raise ValueError("Hosts must have distinct controls")
    for i,row in enumerate(frames,1):
        if row["frame"]!=i:
            raise ValueError("Noncontiguous animation frames")
        for name in HOSTS:
            values=row[name]
            for key,bound in (("jaw",1),("blink",1),("pitch",.1),("yaw",.1)):
                v=values[key]
                if type(v) not in (int,float) or not -bound<=v<=bound or (key in ("jaw","blink") and v<0):
                    raise ValueError("Invalid animation value")
    for event in plan["events"]:
        for frame,cam in event["cuts"]:
            if not 1<=frame<=plan["frame_end"] or cam not in ("CAM_WIDE","CAM_ELIAS","CAM_GRANT"):
                raise ValueError("Invalid camera cut")
            if scene.objects[cam].type!="CAMERA":
                raise ValueError("Missing camera")
    return resolved


def apply(scene, plan, bindings):
    controls=validate(scene,plan,bindings)
    # Work only in a separate rehearsal copy. No rig discovery by guessing.
    scene.render.fps=30
    scene.render.fps_base=1
    scene.frame_start,scene.frame_end=1,plan["frame_end"]
    for row in plan["frames"]:
        frame=row["frame"]
        for name,(jaw,blink,head,rest) in controls.items():
            values=row[name]
            for control,value in ((jaw,values["jaw"]),(blink,values["blink"])):
                control.value=value
                control.keyframe_insert(data_path="value",frame=frame,group="Night Signal rehearsal")
            head.rotation_euler=rest
            head.rotation_euler.x+=values["pitch"]
            head.rotation_euler.z+=values["yaw"]
            head.keyframe_insert(data_path="rotation_euler",frame=frame,group="Night Signal rehearsal")
    for marker in list(scene.timeline_markers):
        if marker.name.startswith("NS_CUT_"):
            scene.timeline_markers.remove(marker)
    for event in plan["events"]:
        for f,cam in event["cuts"]:
            mark=scene.timeline_markers.new("NS_CUT_"+str(f),frame=f)
            mark.camera=scene.objects[cam]
    scene.camera=scene.objects["CAM_WIDE"]
    scene.frame_set(1)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--bindings",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise FileExistsError("Use a new rehearsal blend path")
    apply(bpy.context.scene,json.loads(a.plan.read_text()),json.loads(a.bindings.read_text()))
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))


if __name__=="__main__":
    main()

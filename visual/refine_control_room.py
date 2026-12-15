"""Add a real recessed control booth and believable monitor wiring to a saved studio.

Run after the midnight environment overlay. Never rebuild the hosts or cameras.
"""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_night_signal as ns

COLLECTION = "08 Control room and broadcast hardware"
PROTECTED = ("HOST_ELIAS", "HOST_GRANT", "CAM_WIDE", "CAM_ELIAS", "CAM_GRANT", "CAM_BREAK")


def stem(obj):
    name, sep, suffix = obj.name.rpartition(".")
    return name if sep and suffix.isdigit() else obj.name


def hide(obj):
    obj.hide_render = True
    obj.hide_set(True)


def snapshot(scene):
    return {
        "transforms": {name: [list(row) for row in scene.objects[name].matrix_world] for name in PROTECTED},
        "camera": scene.camera.name if scene.camera else None,
        "markers": [(m.name, m.frame, m.camera.name if m.camera else None) for m in scene.timeline_markers],
        "range": [scene.frame_start, scene.frame_end],
    }


def boxes(name, elements, mat):
    """Batch little rectangular hardware details into one mesh per material."""
    vertices, faces = [], []
    for center, dims in elements:
        x,y,z = center
        a,b,c = (v/2 for v in dims)
        i=len(vertices)
        vertices.extend((x+dx*a,y+dy*b,z+dz*c) for dx,dy,dz in
                        ((-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
                         (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)))
        faces.extend(tuple(i+j for j in face) for face in
                     ((3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(vertices,[],faces)
    mesh.update()
    return ns.place(bpy.data.objects.new(name,mesh),name,mat)


def optional_glass():
    """Subtle reflection over the aperture; optional because Eevee paths differ."""
    mat=bpy.data.materials.new("Control booth / optional thin window reflection")
    mat.use_nodes=True
    n, links=mat.node_tree.nodes,mat.node_tree.links
    n.clear()
    out=n.new("ShaderNodeOutputMaterial")
    clear=n.new("ShaderNodeBsdfTransparent")
    reflection=n.new("ShaderNodeBsdfPrincipled")
    reflection.inputs["Base Color"].default_value=(.31,.34,.38,1)
    reflection.inputs["Metallic"].default_value=1
    reflection.inputs["Roughness"].default_value=.12
    mix=n.new("ShaderNodeMixShader")
    mix.inputs[0].default_value=.065
    links.new(clear.outputs[0],mix.inputs[1])
    links.new(reflection.outputs[0],mix.inputs[2])
    links.new(mix.outputs[0],out.inputs["Surface"])
    return mat


def preflight(scene):
    if COLLECTION in bpy.data.collections or scene.get("control_room_detail_version"):
        raise ValueError("Control room pass already applied")
    if scene.get("midnight_detail_version") != 1:
        raise ValueError("Apply the midnight environment pass first")
    for name in PROTECTED+("Rear wall","Dark observation window","Control-room window frame",
                            "Main desk top","Central mixing console"):
        if name not in scene.objects:
            raise ValueError("Missing studio object: "+name)
    wall=scene.objects["Rear wall"]
    if (wall.type!="MESH" or not wall.data.materials or wall.parent is not None
            or (wall.location-Vector((0,2.9,1.65))).length>.015
            or (wall.dimensions-Vector((7.8,.18,3.3))).length>.015
            or any(abs(v)>1e-5 for v in wall.rotation_euler)):
        raise ValueError("Rear wall no longer matches original geometry; review manually")
    arch=bpy.data.collections.get("01 Architecture")
    hardware=bpy.data.collections.get("03 Broadcast hardware")
    if not arch or not hardware:
        raise ValueError("Source architecture/hardware collections missing")
    groups=[]
    for x in (-.43,.43):
        parts=[o for o in hardware.objects if stem(o) in
               ("Monitor chassis","Monitor display","Monitor status","Monitor waveform")
               and abs(o.location.x-x)<.34]
        if sum(stem(o)=="Monitor chassis" for o in parts)!=1 or sum(stem(o)=="Monitor display" for o in parts)!=1:
            raise ValueError("Monitor layout changed; review manually")
        if any(o.parent or o.animation_data for o in parts):
            raise ValueError("Monitor has parenting or animation; do not rotate automatically")
        groups.append((x,parts))
    return wall,arch,groups


def apply(scene, *, glass=False):
    bpy.context.view_layer.update()
    wall,arch,groups=preflight(scene)
    before=snapshot(scene)
    count_before=len(scene.objects)
    ns.collection(COLLECTION)
    paint=wall.data.materials[0]
    dark=ns.material("Control booth / charcoal powder coat",(.025,.030,.035),.56,grain=True)
    metal=ns.material("Control booth / worn grey steel",(.17,.19,.20),.38,.6)
    rubber=ns.material("Control booth / soft black rubber",(.014,.016,.017),.8)
    wood=ns.material("Control booth / smoked walnut",(.095,.038,.018),.43,grain=True)
    felt=ns.material("Control booth / charcoal absorber",(.035,.040,.044),.95,grain=True)
    cream=ns.material("Control booth / meter scale",(.60,.49,.30),.8,emission=.22)
    ink=ns.material("Control booth / ink",(.026,.024,.021),.8)
    led=ns.material("Control booth / restrained green",(.16,.55,.25),.4,emission=1.2)
    amber=ns.material("Control booth / amber pilot",(.9,.33,.05),.4,emission=1.5)
    screen=ns.material("Control booth / standby phosphor",(.05,.15,.12),.7,emission=.45)

    # Replace solid rear wall with four matching sections around a physical opening.
    # Original wall stays in the file, hidden, for rollback. Opening: +/-1.26, 1.40..2.46 m.
    hide(wall)
    hide(scene.objects["Dark observation window"])
    hide(scene.objects["Control-room window frame"])
    for o in arch.objects:
        if stem(o)=="Distant rack indicator":
            hide(o)
    for x in (-2.58,2.58):
        ns.box("Rear wall side / aperture",(x,2.9,1.65),(2.64,.18,3.3),paint,0)
    ns.box("Rear wall under aperture",(0,2.9,.70),(2.52,.18,1.4),paint,0)
    ns.box("Rear wall over aperture",(0,2.9,2.88),(2.52,.18,.84),paint,0)
    # Original frame was a solid box too; replace it with an open four-piece surround.
    # Preserve the existing decorative mullions.
    for x in (-1.3175,1.3175):
        ns.box("Open walnut window side frame",(x,2.76,1.93),(.115,.12,1.28),wood,.012)
    for z in (1.345,2.515):
        ns.box("Open walnut window horizontal frame",(0,2.76,z),(2.52,.12,.11),wood,.012)
    # Deep reveals emphasize the actual wall thickness.
    for x in (-1.245,1.245):
        ns.box("Window jamb",(x,2.85,1.93),(.03,.27,1.06),wood,.004)
    for z in (1.415,2.445):
        ns.box("Window head or sill",(0,2.85,z),(2.52,.27,.03),wood,.004)
    if glass:
        ns.polygon("Optional thin observation pane",
                   [(-1.24,2.76,1.42),(1.24,2.76,1.42),(1.24,2.76,2.44),(-1.24,2.76,2.44)],
                   optional_glass())

    # Small actual room behind the window. No fabricated 2D equipment display on the glass.
    ns.box("Control booth floor",(0,3.75,-.08),(3.05,1.70,.16),dark,.008)
    ns.box("Control booth rear wall",(0,4.57,1.65),(3.05,.14,3.3),felt,.008)
    ns.box("Control booth ceiling",(0,3.80,3.26),(3.05,1.70,.14),felt,.008)
    for x in (-1.53,1.53):
        ns.box("Control booth side wall",(x,3.77,1.65),(.14,1.76,3.3),felt,.008)
    ns.box("Control booth console surface",(0,3.82,1.28),(2.62,.88,.095),wood,.024)
    ns.box("Control booth console front",(0,3.47,1.11),(2.57,.12,.27),dark,.01)
    for x in (-1.12,1.12):
        ns.box("Control booth desk support",(x,3.83,.65),(.24,.72,1.25),dark,.014)

    # Rack-mounted processors and analog VU meters visible through the aperture.
    ticks, vents, lamps=[],[],[]
    for x in (-.78,.78):
        ns.box("Control room rack cabinet",(x,4.13,1.78),(.81,.48,.88),dark,.025)
        for row,label in enumerate(("HYBRID","MONITOR","LIMITER","PREAMP")):
            z=1.49+row*.18
            ns.box("Control rack face",(x,3.875,z),(.73,.045,.154),metal,.008)
            ns.text("Control rack label",label,(x-.17,3.849,z+.055),.025,cream)
            for j in range(5):
                vents.append(((x-.30+j*.034,3.847,z-.025),(.016,.004,.04)))
            lamps.append(((x+.30,3.847,z+.036),(.016,.008,.013)))
            for dx in (.15,.25):
                ns.cyl("Control rack knob",(x+dx,3.838,z-.022),.025,.027,rubber,(0,1,0))
        z=2.055
        for offset in (-.155,.155):
            xx=x+offset
            ns.box("VU bezel",(xx,3.844,z),(.22,.025,.10),dark,.008)
            ns.box("VU scale",(xx,3.827,z),(.195,.006,.08),cream,.005)
            for j in range(9):
                ticks.append(((xx-.076+j*.019,3.821,z+.023),(.0025,.003,.012)))
            ns.rod("VU needle",(xx,3.816,z-.031),(xx+offset*.28,3.816,z+.022),.0015,ink)
    boxes("Control room ventilation slots",vents,ink)
    boxes("Control room meter calibration",ticks,ink)
    boxes("Control room status indicators",lamps,led)
    ns.box("Control booth monitor stand",(0,4.12,1.55),(.18,.20,.30),dark,.015)
    ns.box("Control booth monitor",(0,4.02,1.90),(.58,.13,.40),dark,.025)
    ns.box("Control booth standby display",(0,3.949,1.90),(.50,.008,.30),screen,.006)
    ns.text("Control monitor standby","RX / STANDBY",(0,3.941,1.96),.039,cream)
    ns.text("Control monitor lower line","LOCAL CONTROL",(0,3.941,1.85),.026,cream)
    ns.box("Control booth light fixture",(0,4.0,2.78),(.65,.16,.065),dark,.012)
    ns.box("Control booth diffuser",(0,4.0,2.741),(.57,.11,.01),amber,.004)
    ns.light("Control booth subdued practical",(0,4.0,2.72),(0,3.95,1.68),(1,.72,.47),32,.55)

    # Original desk monitor screens faced the viewer instead of the seated operators.
    # Turn display assemblies about their existing stands, without moving stands or hosts.
    for x,parts in groups:
        pivot=Vector((x,-.15,1.30))
        trans=Matrix.Translation(pivot)@Matrix.Rotation(math.pi,4,"Z")@Matrix.Translation(-pivot)
        for o in parts:
            o.matrix_world=trans@o.matrix_world
        ns.box("Monitor rear ventilation plate",(x,-.20,1.32),(.35,.008,.13),dark,.005)
        boxes("Monitor rear ventilation slots",[
            ((x-.14+j*.025,-.206,1.34),(.012,.004,.06)) for j in range(12)],ink)
        ns.box("Monitor input recess",(x,-.207,1.19),(.22,.012,.042),rubber,.005)
        for i in range(2):
            xx=x-.045+i*.09
            ns.box("Monitor cable plug",(xx,-.222,1.19),(.032,.033,.020),metal,.004)
            ns.cable("Monitor secured cable",[(xx,-.236,1.19),(xx,-.26,1.13),
                     (x,-.26,1.04),(x,-.095,1.004)],.0045,rubber)
        ns.cyl("Monitor desk cable grommet",(x,-.095,.999),.029,.012,dark)

    bpy.context.view_layer.update()
    after=snapshot(scene)
    if before != after:
        raise RuntimeError("Protected host/camera/timeline state changed")
    scene["control_room_detail_version"]=1
    scene["control_room_glass"]="optional reflection" if glass else "open aperture / no glass shader"
    scene["environment_review"]="Native visual acceptance pending"
    return {"schema":1,"protected_state_unchanged":True,"object_count_before":count_before,
            "object_count_after":len(scene.objects),"glass_enabled":glass,
            "monitor_orientation":"faces seated hosts","rear_window":"physical aperture"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--report",type=Path)
    p.add_argument("--glass",action="store_true")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Use an existing studio input and a new output file")
    if a.report and (a.report.exists() or a.report.resolve()==a.output.resolve()):
        raise FileExistsError(a.report)
    report=apply(bpy.context.scene,glass=a.glass)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open("x",encoding="utf-8") as out:
            json.dump(report,out,indent=2)
    print(json.dumps(report))


if __name__=="__main__":
    main()

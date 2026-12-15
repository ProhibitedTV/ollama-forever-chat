"""Fourth environment pass: vintage radio hardware and acoustic treatment.

Apply to a saved control-room refinement. Never replace character meshes,
animation, camera placement, or the existing investigation board.
"""
import argparse
import json
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_night_signal as ns
from refine_control_room import snapshot, boxes, PROTECTED
from cozy_details import apply as apply_cozy

COLLECTION = "09 Acoustic and heritage detail"


def fabric_shader(name, rgb, scale=140, bump=.0008):
    """Fine crossing thread pattern, not individually modeled threads."""
    m = ns.material(name, rgb, .9)
    n, l = m.node_tree.nodes, m.node_tree.links
    bsdf = n.get("Principled BSDF")
    coords = n.new("ShaderNodeTexCoord")
    waves=[]
    for direction in ("X","Z"):
        wave = n.new("ShaderNodeTexWave")
        wave.wave_type="BANDS"
        wave.bands_direction=direction
        wave.wave_profile="SIN"
        wave.inputs["Scale"].default_value=scale
        wave.inputs["Distortion"].default_value=.5
        l.new(coords.outputs["Object"],wave.inputs["Vector"])
        waves.append(wave)
    mul=n.new("ShaderNodeMath")
    mul.operation="MULTIPLY"
    for i,w in enumerate(waves):
        l.new(w.outputs["Fac"],mul.inputs[i])
    fine=n.new("ShaderNodeBump")
    fine.inputs["Strength"].default_value=.20
    fine.inputs["Distance"].default_value=bump
    l.new(mul.outputs[0],fine.inputs["Height"])
    l.new(fine.outputs["Normal"],bsdf.inputs["Normal"])
    bsdf.inputs["Sheen Weight"].default_value=.12
    return m


def mild_wear(mat):
    """Subtle variation in finish, without a large all-over damage mask."""
    n,l=mat.node_tree.nodes,mat.node_tree.links
    bsdf=n.get("Principled BSDF")
    tex=n.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value=20
    tex.inputs["Detail"].default_value=3
    uv=n.new("ShaderNodeTexCoord")
    l.new(uv.outputs["Object"],tex.inputs["Vector"])
    ramp=n.new("ShaderNodeMapRange")
    ramp.inputs["To Min"].default_value=.32
    ramp.inputs["To Max"].default_value=.47
    l.new(tex.outputs["Fac"],ramp.inputs["Value"])
    l.new(ramp.outputs["Result"],bsdf.inputs["Roughness"])


def clock(x,y,z,wood,cream,ink,brass):
    """Static studio wall clock, not a claim about actual broadcast time."""
    ns.cyl("Heritage clock rim",(x,y,z),.148,.044,wood,(0,1,0))
    ns.cyl("Heritage clock dial",(x,y-.026,z),.131,.008,cream,(0,1,0))
    marks=[]
    for i in range(12):
        a=i*math.tau/12
        pos=(x+.112*math.sin(a),y-.033,z+.112*math.cos(a))
        o=ns.box("Clock hour index",pos,(.004,.003,.015),ink,0)
        o.rotation_euler.y=a
    for number,dx,dz in (("12",0,.081),("3",.082,0),("6",0,-.081),("9",-.082,0)):
        ns.text("Clock numeral",number,(x+dx,y-.034,z+dz),.022,ink)
    for a,length,width in ((math.radians(10),.067,.0035),(math.radians(210),.091,.0025)):
        ns.rod("Clock hand",(x,y-.039,z),(x+length*math.sin(a),y-.039,z+length*math.cos(a)),width,ink)
    ns.sphere("Clock pivot",(x,y-.045,z),(.008,.004,.008),brass)


def receiver(x,y,z,black,metal,wood,cream,ink,green,amber):
    """Original fictional period shortwave receiver, no copied brand artwork."""
    ns.box("Shortwave receiver walnut cabinet",(x,y,z),(.55,.32,.23),wood,.02)
    front=y-.164
    ns.box("Receiver machined face",(x,front,z),(.51,.017,.19),metal,.008)
    ns.box("Receiver tuning window",(x-.045,front-.012,z+.043),(.34,.007,.067),black,.005)
    ns.box("Receiver dial scale",(x-.045,front-.017,z+.043),(.318,.004,.047),cream,.002)
    ticks=[]
    for i in range(25):
        xx=x-.19+i*.012
        ticks.append(((xx,front-.021,z+.052),(.002,.002,.014 if i%4==0 else .006)))
    boxes("Receiver dial graduations",ticks,ink)
    ns.text("Receiver dial legend","3     6     9     12     18 MHz",(x-.045,front-.022,z+.029),.012,ink)
    ns.box("Receiver tuning pointer",(x+.035,front-.025,z+.043),(.002,.003,.04),amber,.001)
    ns.cyl("Receiver main tuning knob",(x+.176,front-.027,z+.025),.041,.039,black,(0,1,0))
    ns.cyl("Receiver knob center",(x+.176,front-.050,z+.025),.027,.005,metal,(0,1,0))
    for i,label in enumerate(("GAIN","BAND","BFO","VOL")):
        xx=x-.19+i*.093
        ns.cyl("Receiver secondary control",(xx,front-.020,z-.047),.017,.024,black,(0,1,0))
        ns.text("Receiver control legend",label,(xx,front-.014,z-.079),.011,cream)
    ns.box("Receiver status lens",(x+.176,front-.013,z-.058),(.039,.006,.016),green,.003)
    ns.text("Receiver nameplate","NIGHT SIGNAL / HF",(x-.055,front-.014,z+.084),.013,cream)
    vents=[((x-.20+i*.034,y+.045,z+.117),(.014,.105,.003)) for i in range(12)]
    boxes("Receiver case cooling slots",vents,black)
    for dx in (-.215,.215):
        for dy in (-.10,.10):
            ns.cyl("Receiver rubber foot",(x+dx,y+dy,z-.124),.022,.023,black)


def apply(scene):
    if scene.get("control_room_detail_version") != 1:
        raise ValueError("Run the control room pass first")
    if COLLECTION in bpy.data.collections or scene.get("heritage_detail_version"):
        raise ValueError("Heritage pass already applied")
    for name in PROTECTED+("Main desk top","Elias grille","Grant grille","Rear wall"):
        if name not in scene.objects:
            raise ValueError("Missing expected studio object: "+name)
    bpy.context.view_layer.update()
    protected=snapshot(scene)
    count_before=len(scene.objects)
    ns.collection(COLLECTION)
    rng=random.Random(1996)
    black=ns.material("Heritage / worn black lacquer",(.021,.024,.025),.45,grain=False)
    walnut=ns.material("Heritage / dark oiled wood",(.095,.041,.019),.42,grain=True)
    steel=ns.material("Heritage / brushed aluminum",(.20,.22,.23),.36,.73)
    brass=ns.material("Heritage / aged nickel brass",(.29,.19,.08),.43,.65)
    paper=ns.material("Heritage / cream stock",(.73,.66,.48),.88)
    muted=ns.material("Heritage / faded charcoal print",(.028,.035,.032),.91)
    green=ns.material("Heritage / tuning green",(.10,.48,.24),.45,emission=.65)
    amber=ns.material("Heritage / warm indicator",(.93,.38,.085),.45,emission=.8)
    cream=ns.material("Heritage / backlit tuning paper",(.68,.48,.25),.7,emission=.38)
    felt=fabric_shader("Heritage / woven acoustic fabric",(.037,.046,.052),100,.001)
    grille=fabric_shader("Heritage / microphone woven grille",(.044,.048,.049),280,.00024)
    edge=ns.material("Heritage / dark fabric seams",(.017,.021,.024),.95)

    # Actual layered absorbers, separate timber trim, perimeter seams, not foam pyramids.
    # Side walls face toward the studio, rear panels and archive remain undisturbed.
    for side in (-1,1):
        x=side*3.78
        for y in (-1.0,.36,1.72):
            ns.box("Side acoustic absorber backing",(x,y,1.89),(.10,1.15,1.52),walnut,.018)
            ns.box("Side acoustic fabric",(x-side*.064,y,1.89),(.046,1.08,1.45),felt,.026)
            for dy in (-.52,.52):
                ns.box("Absorber vertical stitched edge",(x-side*.091,y+dy,1.89),(.004,.007,1.39),edge,.001)
        # Carpeted broadband ceiling cloud; no fixture or camera relocation.
        ns.box("Suspended ceiling absorber",(side*1.68,.28,3.15),(1.36,2.70,.11),felt,.025)
        for y in (-.91,1.47):
            ns.rod("Ceiling cloud suspension",(side*1.68,y,3.20),(side*1.68,y,3.28),.004,steel)

    # Two original grille objects are the only microphone surfaces replaced.
    # Avoid changes to their transforms or rig/boom hierarchy.
    for name in ("Elias grille","Grant grille"):
        obj=scene.objects[name]
        if obj.type!="MESH":
            raise ValueError("Microphone grille replaced; inspect manually")
        obj.data=obj.data.copy()
        obj.data.materials.clear()
        obj.data.materials.append(grille)
    desk=scene.objects["Main desk top"]
    if desk.data.materials:
        desk.data=desk.data.copy()
        m=desk.data.materials[0].copy()
        m.name="Heritage / walnut satin finish variation"
        mild_wear(m)
        desk.data.materials[0]=m

    # Low cabinets fit between the rear racks and side walls; stay outside host performance area.
    for x in (-3.32,3.32):
        ns.box("Vintage low cabinet carcass",(x,1.76,.43),(.62,.67,.86),walnut,.024)
        ns.box("Cabinet top",(x,1.76,.88),(.66,.70,.055),walnut,.013)
        for z in (.29,.59):
            ns.box("Cabinet drawer front",(x,1.412,z),(.55,.025,.25),walnut,.008)
            ns.rod("Cabinet drawer pull",(x-.09,1.383,z),(x+.09,1.383,z),.009,brass)
    # Cabinet top is .9075 m; receiver feet extend .1355 m below center.
    receiver(-3.32,1.74,1.043,black,steel,walnut,cream,muted,green,amber)

    # A compact real-world-style reference archive, not fabricated news or classified records.
    for i,label in enumerate(("FIELD LOG","HF LOG","EVP NOTES")):
        x=3.065+i*.09
        h=.20+rng.uniform(0,.10)
        ns.box("Heritage archive volume",(x,1.76,.9075+h/2),(.089,.25,h),felt if i%2 else black,.007)
        ns.box("Archive spine label",(x,1.631,.98),(.072,.006,.054),paper,.003)
        ns.text("Archive spine lettering",label,(x,1.626,.98),.012,muted)
    # Sit on the cabinet top, behind the books and clock base, with 5 mm clearance.
    ns.box("QSL card index box",(3.32,1.995,.9725),(.32,.21,.13),steel,.009)
    ns.text("QSL index label","QSL / RECEPTION",(3.32,1.884,.9725),.025,paper)
    # Clock sits directly on a low foot on the right-hand cabinet top.
    ns.box("Clock display base",(3.48,1.72,.925),(.30,.22,.035),walnut,.009)
    clock(3.48,1.72,1.0905,walnut,paper,muted,brass)

    # Analog tuning log, paper stack at the desk edge; avoid hosts' hands.
    for i in range(4):
        o=ns.box("Tuning log loose sheet",(-1.73,-1.03,.998+i*.0024),(.22,.15,.002),paper,0)
        o.rotation_euler.z=math.radians(-6+i*3)
    ns.text("Tuning log page heading","RECEPTION LOG",(-1.73,-1.075,1.009),.014,muted,(0,0,0))
    for i in range(4):
        ns.box("Tuning log ruled row",(-1.73,-1.048+i*.022,1.009),(.16,.001,.001),muted,0)

    cozy=apply_cozy(scene)

    # Reduce sculpted-looking procedural roughness on existing archival furniture only
    # by adding a material with millimeter-scale relief to the newly introduced fabrics.
    bpy.context.view_layer.update()
    if snapshot(scene)!=protected:
        raise RuntimeError("Protected camera/host/timeline state changed")
    scene["heritage_detail_version"]=1
    scene["environment_review"]="Native visual acceptance pending"
    return {"schema":1,"protected_state_unchanged":True,
            "objects_before":count_before,"objects_after":len(scene.objects),
            "receiver":"fictional original shortwave hardware",
            "clock":"static scenic prop","cozy":cozy}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--report",type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Use a saved input and a new output blend")
    if a.report and (a.report.exists() or a.report.resolve()==a.output.resolve()):
        raise FileExistsError(a.report)
    report=apply(bpy.context.scene)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open("x",encoding="utf-8") as f:
            json.dump(report,f,indent=2)
    print(json.dumps(report))


if __name__=="__main__":
    main()

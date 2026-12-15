"""Build an editable Night Signal studio in Blender 4.x (no downloaded assets)."""
import argparse
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector

rng = random.Random(42)
COL = None


def collection(name):
    global COL
    COL = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(COL)
    return COL


def place(obj, name, mat=None):
    obj.name = name
    if mat is not None:
        obj.data.materials.append(mat)
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    COL.objects.link(obj)
    return obj


def material(name, rgb, rough=.5, metal=0, emission=0, grain=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*rgb, 1)
    n = m.node_tree.nodes
    b = n.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Color"].default_value = (*rgb, 1)
    b.inputs["Emission Strength"].default_value = emission
    if grain:
        tex = n.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 35
        tex.inputs["Detail"].default_value = 3
        bump = n.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .16
        bump.inputs["Distance"].default_value = .025
        m.node_tree.links.new(tex.outputs["Fac"], bump.inputs["Height"])
        m.node_tree.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def box(name, pos, dims, mat, bevel=.015):
    bpy.ops.mesh.primitive_cube_add(size=1, location=pos)
    o = bpy.context.object
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("Machined edges", "BEVEL")
        mod.width, mod.segments = bevel, 3
        o.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return place(o, name, mat)


def sphere(name, pos, dims, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, location=pos)
    o = bpy.context.object
    o.scale = dims
    for p in o.data.polygons:
        p.use_smooth = True
    return place(o, name, mat)


def cyl(name, pos, radius, depth, mat, direction=(0, 0, 1)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth, location=pos)
    o = bpy.context.object
    o.rotation_euler = Vector(direction).to_track_quat("Z", "Y").to_euler()
    return place(o, name, mat)


def rod(name, a, b, radius, mat):
    a, b = Vector(a), Vector(b)
    return cyl(name, (a+b)/2, radius, (b-a).length, mat, b-a)


def cable(name, points, radius, mat):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.bevel_depth = radius
    c.bevel_resolution = 3
    sp = c.splines.new("BEZIER")
    sp.bezier_points.add(len(points)-1)
    for p, co in zip(sp.bezier_points, points):
        p.co = co
        p.handle_left_type = p.handle_right_type = "AUTO"
    return place(bpy.data.objects.new(name, c), name, mat)


def text(name, body, pos, size, mat, rotation=(math.pi/2, 0, 0)):
    c = bpy.data.curves.new(name, "FONT")
    c.body, c.size, c.align_x, c.align_y = body, size, "CENTER", "CENTER"
    c.extrude = .0008
    o = bpy.data.objects.new(name, c)
    o.location, o.rotation_euler = pos, rotation
    return place(o, name, mat)


def polygon(name, coords, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(coords, [], [list(range(len(coords)))])
    mesh.update()
    return place(bpy.data.objects.new(name, mesh), name, mat)


def camera(name, loc, target, lens):
    d = bpy.data.cameras.new(name)
    d.lens = lens
    o = bpy.data.objects.new(name, d)
    o.location = loc
    o.rotation_euler = (Vector(target)-o.location).to_track_quat("-Z", "Y").to_euler()
    return place(o, name)


def light(name, loc, target, color, power, size):
    d = bpy.data.lights.new(name, "AREA")
    d.color, d.energy, d.shape, d.size = color, power, "DISK", size
    o = bpy.data.objects.new(name, d)
    o.location = loc
    o.rotation_euler = (Vector(target)-o.location).to_track_quat("-Z", "Y").to_euler()
    return place(o, name)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.world = bpy.data.worlds.new("Midnight exterior")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.025,.035,.06,1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = .25
    scene.view_settings.view_transform = "AgX"

    walnut = material("Walnut / worn satin", (.12,.052,.022), .42, grain=True)
    black = material("Black powder coat", (.026,.032,.039), .52, grain=True)
    steel = material("Brushed steel", (.24,.28,.32), .32,.82)
    brass = material("Aged brass", (.37,.21,.07), .4,.65)
    fabric = material("Acoustic charcoal", (.042,.052,.067), .92, grain=True)
    wall = material("Deep petrol paint", (.035,.065,.085), .82, grain=True)
    floor = material("Smoked oak", (.10,.073,.05), .67, grain=True)
    ivory = material("Warm ivory", (.78,.72,.52), .66)
    paper = material("Aged case paper", (.52,.43,.28), .9, grain=True)
    red = material("On air red", (.95,.035,.012), .3, emission=3)
    amber = material("Amber instrument", (1,.42,.07), .4, emission=2)
    green = material("Phosphor green", (.13,.85,.32), .4, emission=1.7)
    blue = material("Monitor blue", (.065,.30,.7), .4, emission=.8)
    ink = material("Case file ink", (.035,.045,.04), .9)
    sky = material("Poster midnight", (.025,.05,.075), .8)
    hill = material("Poster forest", (.09,.18,.15), .9)
    fog = material("Poster distant hill", (.22,.34,.32), .85)

    collection("01 Architecture")
    box("Floor", (0,0,-.09),(7.8,7,.18),floor)
    for i in range(23):
        box("Oak seam",(-3.8+i*.34,0,.003),(.006,6.8,.004),black,0)
    box("Rear wall",(0,2.9,1.65),(7.8,.18,3.3),wall)
    for x in (-3.9,3.9):
        box("Side wall",(x,0,1.65),(.18,5.8,3.3),wall)
    box("Ceiling",(0,0,3.34),(7.8,7,.12),fabric)
    for z in (.14,3.12):
        box("Wall trim",(0,2.78,z),(7.7,.065,.11),walnut)
    for x in (-3.45,-2.98,2.98,3.45):
        box("Acoustic panel",(x,2.76,1.65),(.38,.13,2.55),fabric)
        for i in range(6):
            box("Absorber rib",(x-.16+i*.064,2.675,1.65),(.022,.035,2.48),black,.006)
    box("Control-room window frame",(0,2.76,1.93),(2.75,.12,1.28),walnut)
    box("Dark observation window",(0,2.68,1.93),(2.52,.035,1.06),black)
    for x in (-.84,0,.84):
        box("Window mullion",(x,2.64,1.93),(.035,.04,1.06),steel,.005)
    for x in (-1.05,-.7,-.35,0,.35,.7,1.05):
        box("Distant rack indicator",(x,2.65,1.56),(.11,.008,.024),green,.003)

    collection("02 Broadcast furniture")
    box("Main desk top",(0,-.62,.94),(4.85,1.24,.105),walnut,.055)
    box("Desk fascia",(0,-1.18,.67),(4.56,.15,.48),walnut,.035)
    for x in (-2.05,2.05):
        box("Desk pedestal",(x,-.55,.45),(.36,.83,.84),black,.035)
    for x, name in ((-1.2,"Elias Vale"),(1.2,"Grant Mercer")):
        box(name+" seat",(x,.52,.49),(.62,.58,.13),fabric,.065)
        box(name+" back",(x,.78,.85),(.63,.16,.66),fabric,.08)
        cyl(name+" chair post",(x,.52,.25),.055,.42,steel)
        for a in range(5):
            t=a*math.tau/5
            rod("Chair base",(x,.52,.12),(x+.33*math.cos(t),.52+.33*math.sin(t),.07),.023,black)
        for side in (-1,1):
            box("Armrest",(x+side*.35,.52,.67),(.1,.39,.07),black,.03)
        # Anchors for separately sourced, seated human meshes/rigs.
        anchor = bpy.data.objects.new("HOST_"+("ELIAS" if x<0 else "GRANT"),None)
        anchor.location = (x,.50,.55)
        anchor.empty_display_type = "ARROWS"
        anchor.empty_display_size = .2
        place(anchor,anchor.name)
        anchor["role"] = name
        anchor["eye_height_world_m"] = 1.53
        anchor["facing"] = "-Y"
        box("Host name plate",(x,-1.255,.73),(.82,.025,.13),black,.012)
        text("Host name",name.upper(),(x,-1.271,.73),.073,ivory)

    collection("03 Broadcast hardware")
    for x, sign, host in ((-1.2,-1,"Elias"),(1.2,1,"Grant")):
        base = (x+sign*.52,-.68,1.01)
        joint = (x+sign*.48,-.57,1.50)
        tip = (x+sign*.10,-.12,1.39)
        cyl(host+" boom clamp",base,.085,.07,black)
        rod(host+" lower boom",base,joint,.025,black)
        rod(host+" upper boom",joint,tip,.023,black)
        for p in (base,joint,tip):
            sphere("Boom hinge",p,(.048,.048,.048),steel)
        a=Vector(tip); b=Vector((x,-.02,1.45))
        rod(host+" microphone body",a,b,.065,black)
        sphere(host+" grille",b,(.071,.071,.085),fabric)
        cable(host+" XLR cable",[base,(base[0],-.72,1.27),joint,tip],.009,black)
        # small notes, pencil, coffee and headset at each station
        box(host+" notepad",(x,-.86,1.012),(.31,.22,.017),paper,.004)
        for k in range(6):
            box("Notebook ruled line",(x,-.94+k*.027,1.023),(.25,.002,.002),ink,0)
        rod("Pencil",(x-.13,-.73,1.025),(x+.12,-.73,1.025),.006,brass)
        mugx=x-sign*.36
        cyl("Coffee mug",(mugx,-.54,1.09),.071,.17,ivory)
        cyl("Coffee surface",(mugx,-.54,1.179),.061,.004,ink)
        cable("Mug handle",[(mugx+.07,-.54,1.15),(mugx+.14,-.54,1.12),(mugx+.14,-.54,1.07),(mugx+.07,-.54,1.04)],.015,ivory)
        hx=x+sign*.86
        for dx in (-.085,.085):
            cyl("Headphone earcup",(hx+dx,-.94,1.065),.062,.055,black,(1,0,0))
        cable("Headphone band",[(hx-.085,-.94,1.08),(hx-.10,-.94,1.20),(hx,-.94,1.25),(hx+.10,-.94,1.20),(hx+.085,-.94,1.08)],.017,black)
    box("Central mixing console",(0,-.71,1.035),(.82,.66,.085),black,.025)
    for i in range(10):
        x=-.34+i*.075
        for j in range(3):
            cyl("EQ knob",(x,-.48-j*.075,1.097),.019,.033,steel)
        box("Fader slot",(x,-.84,1.083),(.012,.19,.006),ink,.002)
        box("Fader cap",(x,-.89+rng.random()*.10,1.101),(.046,.035,.022),ivory,.004)
        box("Channel signal",(x,-.38,1.087),(.035,.022,.006),green if i<8 else amber,.002)
    for x in (-.43,.43):
        box("Monitor pedestal",(x,-.20,1.02),(.29,.23,.04),black)
        box("Monitor upright",(x,-.20,1.14),(.06,.07,.22),steel)
        box("Monitor chassis",(x,-.15,1.30),(.68,.09,.39),black,.025)
        box("Monitor display",(x,-.201,1.30),(.62,.008,.33),sky,.005)
        text("Monitor status","CALL QUEUE" if x<0 else "SIGNAL / RX",(x,-.208,1.41),.04,green)
        for i in range(26):
            h=.015+rng.random()*.09
            box("Monitor waveform",(x-.27+i*.021,-.209,1.28),( .012,.003,h),green if x<0 else blue,.001)
    # Rack equipment and vintage receiver behind presenters.
    for x in (-2.57,2.57):
        box("Equipment rack",(x,2.36,.69),(.69,.69,1.38),black,.025)
        for i in range(7):
            z=.21+i*.16
            box("Rack face",(x,1.997,z),(.61,.045,.135),steel,.005)
            for k in range(7):
                box("Rack ventilation",(x-.24+k*.039,1.97,z),(.019,.003,.052),ink,.002)
            cyl("Rack knob",(x+.22,1.958,z),.037,.035,black,(0,1,0))
            box("Rack LED",(x+.11,1.968,z),(.021,.008,.02),green,.003)

    collection("04 Paranormal archive")
    # Original geometric homage, not a reproduction of the television poster artwork.
    px, pz = -2.1, 2.08
    box("Believe poster frame",(px,2.72,pz),(1.05,.095,1.34),walnut,.025)
    box("Believe poster paper",(px,2.662,pz),(.96,.012,1.25),sky,.004)
    y=2.648
    polygon("Distant hills",[(px-.47,y,pz-.16),(px-.47,y,pz+.04),(px-.24,y,pz+.28),(px-.05,y,pz+.08),(px+.21,y,pz+.30),(px+.47,y,pz+.09),(px+.47,y,pz-.16)],fog)
    polygon("Forest horizon",[(px-.47,y-.004,pz-.26),(px-.47,y-.004,pz-.04),(px-.19,y-.004,pz+.06),(px+.06,y-.004,pz-.12),(px+.32,y-.004,pz+.08),(px+.47,y-.004,pz-.02),(px+.47,y-.004,pz-.26)],hill)
    for i in range(15):
        x=px-.44+i*.061
        z=pz-.20+rng.random()*.10
        h=.07+rng.random()*.14
        polygon("Pine silhouette",[(x-.037,y-.008,z),(x,y-.008,z+h),(x+.037,y-.008,z)],ink)
    sphere("Original UFO silhouette",(px+.06,y-.015,pz+.35),(.21,.012,.045),steel)
    sphere("UFO dome",(px+.06,y-.018,pz+.385),(.085,.013,.035),steel)
    for i in range(5):
        sphere("Saucer lights",(px-.08+i*.07,y-.032,pz+.34),(.015,.009,.012),amber)
    for i in range(19):
        sphere("Poster star",(px+rng.uniform(-.43,.43),y-.006,pz+rng.uniform(.14,.57)),(.004,.003,.004),ivory)
    text("Believe poster lettering","I WANT TO\nBELIEVE",(px,y-.015,pz-.43),.115,ivory)
    # Corkboard of labelled cultural references, original fictional notes.
    box("Evidence corkboard",(2.08,2.73,2.05),(1.36,.09,1.18),walnut,.02)
    box("Cork insert",(2.08,2.675,2.05),(1.25,.012,1.07),paper,.008)
    cards=[("ROSWELL / 1947",1.78,2.36),("WOW! / 1977",2.38,2.36),("MOTHMAN / 1966",1.78,2.02),("RENDLESHAM / 1980",2.38,2.02),("NUMBERS STATIONS",1.78,1.69),("FREQUENCY LOG",2.38,1.69)]
    for label,x,z in cards:
        box("Archive note "+label,(x,2.655,z),(.54,.01,.27),ivory,.003)
        text(label,label,(x,2.644,z+.065),.039,ink)
        for i in range(3):
            box("Case note line",(x,2.642,z-.015-i*.036),(.37-rng.random()*.1,.003,.007),ink,0)
        sphere("Pin",(x,2.632,z+.12),(.014,.009,.014),red)
    for a,b in ((0,3),(1,4),(2,5)):
        _,x,z=cards[a]; _,xx,zz=cards[b]
        cable("Evidence thread",[(x,2.63,z+.12),((x+xx)/2,2.62,(z+zz)/2+.12),(xx,2.63,zz+.12)],.003,red)
    box("Archive shelf",(0,2.47,.95),(2.3,.55,.065),walnut)
    for i,label in enumerate(("EVP","UFO","CRYPTIDS","SIGNALS","CASE LOG","FIELD NOTES")):
        x=-.98+i*.12
        h=.24+rng.random()*.09
        box("Archive binder "+label,(x,2.44,1.0+h/2),(.10,.30,h),fabric if i%2 else wall,.007)
        text("Binder label",label,(x,2.283,1.07),.024,ivory)
    # Small saucer model, spirit-box receiver and reel recorder.
    sphere("Saucer model",(.20,2.40,1.09),(.20,.13,.05),steel)
    sphere("Saucer model dome",(.20,2.40,1.15),(.07,.07,.05),steel)
    box("Spirit box",(.65,2.42,1.13),(.27,.24,.28),black,.02)
    box("Spirit box display",(.65,2.292,1.19),(.20,.009,.06),green,.004)
    text("Spirit box label","EVP / SCAN",(.65,2.283,1.08),.035,ivory)
    rod("Spirit box antenna",(.72,2.44,1.26),(.83,2.44,1.55),.007,steel)
    box("Reel recorder",(1.00,2.40,1.13),(.30,.24,.29),walnut,.012)
    for x in (.93,1.07):
        cyl("Tape reel",(x,2.267,1.16),.06,.022,steel,(0,1,0))
        cyl("Tape hub",(x,2.25,1.16),.016,.023,black,(0,1,0))

    collection("05 Station identity")
    box("Station sign housing",(0,2.70,2.80),(2.45,.10,.32),black,.04)
    text("Station sign","THE NIGHT SIGNAL",(0,2.637,2.80),.19,amber)
    box("On air housing",(0,2.68,1.25),(.66,.10,.19),black,.025)
    onair=box("ON AIR lamp",(0,2.616,1.25),(.58,.025,.14),red,.015)
    text("ON AIR label","ON AIR",(0,2.593,1.25),.10,ivory)
    onair["broadcast_state"] = "visual placeholder; drive from verified playout state"
    collection("06 Lighting and cameras")
    light("Warm host key L",(-2.5,-2.5,2.85),(-1.2,.5,1.4),(1,.72,.46),420,2.0)
    light("Warm host key R",(2.5,-2.5,2.85),(1.2,.5,1.4),(1,.79,.56),360,2.0)
    light("Cool rim",(0,2.1,2.95),(0,.4,1.4),(.25,.48,1),380,2.5)
    light("Poster wash",(-2.0,1.5,2.8),(-2.1,2.66,2.08),(.48,.67,1),70,.8)
    light("Archive wash",(2.0,1.5,2.8),(2.08,2.66,2.05),(1,.55,.24),90,.8)
    light("Soft front fill",(0,-3.1,2.4),(0,0,1.3),(.54,.68,1),120,2.8)
    scene.camera=camera("CAM_WIDE",(0,-5.55,2.06),(0,.65,1.54),34)
    camera("CAM_ELIAS",(-2.15,-3.0,1.80),(-1.2,.50,1.52),56)
    camera("CAM_GRANT",(2.15,-3.0,1.80),(1.2,.50,1.52),56)
    camera("CAM_BREAK",(0,-4.25,2.65),(0,1.1,1.52),28)
    scene["studio_status"]="Environment blockout / no human character assets included"
    scene["host_contract"]="HOST_ELIAS and HOST_GRANT; seated rig roots; face -Y; eyes at 1.53m world Z"
    return scene


def main():
    args=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--preview",type=Path)
    p.add_argument("--camera",choices=["CAM_WIDE","CAM_ELIAS","CAM_GRANT","CAM_BREAK"],default="CAM_WIDE")
    a=p.parse_args(args)
    scene=build()
    scene.camera=bpy.data.objects[a.camera]
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.preview:
        a.preview.parent.mkdir(parents=True,exist_ok=True)
        scene.render.resolution_percentage=50
        scene.cycles.samples=24
        scene.render.image_settings.file_format="PNG"
        scene.render.filepath=str(a.preview.resolve())
        bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    main()

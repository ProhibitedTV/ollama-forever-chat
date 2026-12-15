"""Original monoline lettering for the Night Signal neon sign, in metres."""
import math

# Open polylines and closed loops; coordinates normalized to glyph height.
GLYPHS = {
    "T": (((0,1),(.8,1)),((.4,1),(.4,0))),
    "H": (((0,0),(0,1)),((0,.5),(.7,.5)),((.7,0),(.7,1))),
    "E": (((.7,1),(0,1),(0,0),(.7,0)),((0,.52),(.6,.52))),
    "N": (((0,0),(0,1),(.73,0),(.73,1)),),
    "I": (((0,1),(.46,1)),((.23,1),(.23,0)),((0,0),(.46,0))),
    "G": (((.74,.8),(.61,1),(.17,1),(0,.82),(0,.18),(.17,0),(.62,0),(.74,.15),(.74,.46),(.43,.46)),),
    "S": (((.74,.82),(.60,1),(.16,1),(0,.82),(0,.62),(.16,.5),(.58,.5),(.74,.36),(.74,.18),(.58,0),(.14,0),(0,.16)),),
    "A": (((0,0),(.36,1),(.72,0)),((.15,.4),(.57,.4))),
    "L": (((0,1),(0,0),(.7,0)),),
}


def layout(text, height, center_z, *, gap=.22):
    if not text or not math.isfinite(height) or height<=0 or not math.isfinite(center_z):
        raise ValueError("Invalid lettering dimensions")
    cursor=0.
    paths=[]
    for char in text:
        if char==" ":
            cursor+=.44
            continue
        if char not in GLYPHS:
            raise ValueError("Unsupported letter: "+char)
        glyph=GLYPHS[char]
        width=max(x for stroke in glyph for x,z in stroke)
        paths.extend(tuple((cursor+x,z) for x,z in stroke) for stroke in glyph)
        cursor+=width+gap
    if not paths:
        raise ValueError("Empty sign")
    width=max(x for stroke in paths for x,z in stroke)
    return [tuple(((x-width/2)*height,center_z+(z-.5)*height) for x,z in stroke)
            for stroke in paths]


def sign_paths():
    return layout("THE",.065,2.915)+layout("NIGHT SIGNAL",.178,2.765)

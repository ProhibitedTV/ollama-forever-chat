"""Meter-scale scenic patch routing and compact two-reel tape transport."""
import math

# Existing mixer rear panel is visible to the audience; cables descend
# near its front-facing edge, below the desk, never across the faders.
def patch_routes():
    return tuple(((x,-1.057,1.036),(x,-1.100,1.036),
                  (x,-1.155,1.012),(x,-1.233,1.005),
                  (x,-1.275,.963),(x,-1.275,.886),
                  (x,-1.275,.852),(x,-1.275,.825))
                 for x in (-.312,-.234,.312))

def tape_route():
    # Coordinates on recorder front, below the two reel hubs.
    return ((.93,2.222,1.108),(.952,2.222,1.071),
            (.982,2.222,1.068),(1.018,2.222,1.068),
            (1.048,2.222,1.071),(1.07,2.222,1.108))

def validate():
    for route in patch_routes():
        if any(y> -1.05 or z<.80 or z>1.05 for _,y,z in route):
            raise ValueError("Patch route intersects operator surface")
        if any(b[1]>a[1]+1e-8 for a,b in zip(route,route[1:])):
            raise ValueError("Patch route doubles back")
    if any(not .85<x<1.15 or not .985<z<1.275 for x,_,z in tape_route()):
        raise ValueError("Tape leaves recorder face")

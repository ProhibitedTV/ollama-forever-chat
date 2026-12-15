"""Meter-scale layout for the original .82 x .66 m Night Signal console."""
from dataclasses import dataclass

LABELS=("ELIAS","GRANT","MAIL","RX","BED","FX","AUX","SPARE","L","R")
TOP=1.0775
CENTER_Y=-.71
WIDTH=.82
DEPTH=.66

@dataclass(frozen=True)
class Strip:
    x:float
    label:str
    fader_y:float
    master:bool

def strips():
    return tuple(Strip(round(-.351+i*.078,3),label,
                       -.52+(-.016,.018,.005,-.023,.008,-.026,.014,-.04,.01,.01)[i],
                       i>=8) for i,label in enumerate(LABELS))

def connector_centers():
    return tuple(round(-.312+i*.078,3) for i in range(9))

def validate():
    for s in strips():
        if abs(s.x)+.033>=WIDTH/2 or not -.60<s.fader_y<-.45:
            raise ValueError("Channel outside panel")
    if any(b.x-a.x<.07 for a,b in zip(strips(),strips()[1:])):
        raise ValueError("Channel spacing")
    if any(abs(x)+.014>=WIDTH/2 for x in connector_centers()):
        raise ValueError("Connector outside rear panel")

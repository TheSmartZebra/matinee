"""From what chance on the fast look counts as a hint (1), as mild (2) and as strong (3), for every kind of scene.

These numbers belong to the picture model that ships with the app and must be set again when it changes. They come from
15 free films marked by eye (4.7 hours). Each level allows so many false finds an hour: many for violence and fright,
where a missed scene is worse than a lost one, and few for the rest.
"""
import numpy as np

MODEL = 2   # raise it when the picture model changes; every scan notes which one it used
FLOORS = {
    "fighting": (0.52, 0.60, 0.92),
    "weapons": (0.40, 0.50, 0.88),
    "killing": (0.62, 0.72, 0.98),
    "blood": (0.40, 0.50, 0.88),
    "torture": (0.66, 0.74, 0.98),
    "war": (0.40, 0.50, 0.94),
    "disaster": (0.52, 0.62, 0.94),
    "animal_harm": (0.48, 0.60, 0.94),
    "monsters": (0.40, 0.50, 0.88),
    "horror": (0.72, 0.78, 0.96),
    "peril": (0.80, 0.84, 0.96),
    "screaming": (0.74, 0.80, 0.94),
    "supernatural": (0.80, 0.86, 0.98),
    "skulls": (0.68, 0.74, 0.96),
    "bugs": (0.40, 0.50, 0.92),
    "medical": (0.40, 0.50, 0.65),
    "clowns": (0.56, 0.62, 0.80),
    "affection": (0.74, 0.90, 0.92),
    "kissing": (0.54, 0.68, 0.78),
    "passion": (0.56, 0.72, 0.86),
    "sex": (0.80, 0.92, 0.96),
    "nudity": (0.76, 0.84, 0.90),
    "revealing": (0.74, 0.84, 0.90),
    "alcohol": (0.58, 0.74, 0.90),
    "smoking": (0.72, 0.90, 0.98),
    "drugs": (0.54, 0.74, 0.96),
    "gambling": (0.40, 0.50, 0.65),
    "sadness": (0.66, 0.82, 0.98),
    "cruelty": (0.66, 0.70, 0.98),
    "captivity": (0.72, 0.94, 0.98),
    "selfharm": (0.48, 0.68, 0.86),
    "crime": (0.56, 0.74, 0.88),
    "gross": (0.58, 0.80, 0.96),
    "arguing": (0.56, 0.78, 0.98),
}
OTHER = (0.57, 0.74, 0.94)   # a parent's own descriptions, and kinds with too little material to judge


FIRST = (0.65, 0.65, 0.85)   # for every kind, in a scan made with the picture model of version 0.1.0


def old(data):
    return data.get("look", 1) < MODEL


def floor(what):
    """The lowest chance that counts at all."""
    return FLOORS.get(what, OTHER)[0]


def certainty(what, chance, unsure=False, old=False):
    """The chance on one scale for every kind, so that a list can be sorted by it: 0.3 just counts, 0.5 is mild, 0.8 strong."""
    at = np.interp(chance, (0, *(FIRST if old else FLOORS.get(what, OTHER)), 1), (0, 0.3, 0.5, 0.8, 0.95))
    return round(float(min(at, 0.25) if unsure else at), 2)


def strength(what, chance, old=False):
    """0 = nothing, 1 = a hint, 2 = mild, 3 = strong. The fast look never says 4."""
    return sum(chance >= x for x in (FIRST if old else FLOORS.get(what, OTHER)))

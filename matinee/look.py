"""From what chance on the fast look counts as a hint (1), as mild (2) and as strong (3), for every kind of scene.

They stay the same when the picture model or its descriptions change: MARGINS below is what has to be set again then. They come
from free films marked by eye. Each level allows so many false finds an hour: many for violence and fright,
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
MARGINS = {   # how far a picture has to stand out for each level; only these belong to the picture model and its descriptions
    "fighting": (0.0300, 0.0341, 0.0408),
    "weapons": (0.0215, 0.0239, 0.0390),
    "killing": (0.0277, 0.0301, 0.0561),
    "blood": (0.0348, 0.0352, 0.0452),
    "torture": (0.0372, 0.0398, 0.0634),
    "war": (0.0531, 0.0581, 0.0764),
    "disaster": (0.0315, 0.0319, 0.0520),
    "animal_harm": (0.0333, 0.0347, 0.0588),
    "monsters": (0.0184, 0.0260, 0.0411),
    "horror": (0.0301, 0.0310, 0.0485),
    "peril": (0.0304, 0.0333, 0.0447),
    "screaming": (0.0345, 0.0349, 0.0551),
    "supernatural": (0.0382, 0.0440, 0.0607),
    "skulls": (0.0525, 0.0539, 0.0565),
    "bugs": (0.0298, 0.0332, 0.0527),
    "medical": (0.0237, 0.0254, 0.0317),
    "clowns": (0.0295, 0.0310, 0.0395),
    "affection": (0.0363, 0.0480, 0.0493),
    "kissing": (0.0160, 0.0380, 0.0440),
    "passion": (0.0268, 0.0342, 0.0373),
    "sex": (0.0434, 0.0515, 0.0544),
    "nudity": (0.0374, 0.0423, 0.0474),
    "revealing": (0.0277, 0.0325, 0.0362),
    "alcohol": (0.0304, 0.0386, 0.0443),
    "smoking": (0.0479, 0.0587, 0.0657),
    "drugs": (0.0200, 0.0340, 0.0500),
    "gambling": (0.0345, 0.0382, 0.0587),
    "sadness": (0.0359, 0.0363, 0.0654),
    "cruelty": (0.0375, 0.0384, 0.0610),
    "captivity": (0.0415, 0.0584, 0.0668),
    "selfharm": (0.0327, 0.0422, 0.0581),
    "crime": (0.0334, 0.0413, 0.0480),
    "gross": (0.0298, 0.0304, 0.0658),
    "arguing": (0.0481, 0.0487, 0.0493),
    "racism": (0.0349, 0.0418, 0.0422),
}
# Below this a find is kept but marked as unsure, unless a second picture reaches it or a sound fits. Creatures, peril and kisses
# got room below it for films unlike the marked ones, where scenes were missed without it.
SURE = {"monsters": 0.0254, "peril": 0.0324, "kissing": 0.0300, "killing": 0.0367, "fighting": 0.0340}
OTHER = (0.57, 0.74, 0.94)   # a parent's own descriptions, and kinds with too little material to judge


FIRST = (0.65, 0.65, 0.85)   # for every kind, in a scan made with the picture model of version 0.1.0


def chance(what, margin):
    """From how far a picture stands out for a kind to a chance: its three margins become its three levels above, which therefore
    stay what they are for sounds and for older scans."""
    m = MARGINS.get(what)
    if m is None:   # as often over OTHER as before, measured with ten descriptions nobody tuned for
        return 1 / (1 + np.exp(-110 * (margin - 0.036)))
    return np.interp(margin, (m[0] - 0.04, *m, m[2] + 0.04), (0, *FLOORS.get(what, OTHER), 1))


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

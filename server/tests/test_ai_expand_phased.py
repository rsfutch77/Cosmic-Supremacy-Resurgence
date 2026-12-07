"""
test_ai_expand_phased.py: colony targets rank in the Human Governor's phases
============================================================================
    python server/tests/test_ai_expand_phased.py

The home system comes first, then a near system the civ holds nothing in, then
the rest of a near system once every near system is discovered. A planet beyond
the four nearest systems never ranks. Within a phase ore beats food.

The snapshot is a stand-in, so no client is needed.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'client', 'dev_tools', 'ai_player'))

import expand                                                        # noqa: E402


class Sun:
    def __init__(self, i, x):
        self.id, self.pos = i, (float(x), 0.0, 0.0)


class Planet:
    def __init__(self, i, sun, ore=0, food=0, owned=False):
        self.id, self.sun, self.owned = i, sun, owned
        self.resource, self.rates = (0, ore), (food, 0, 0)


class Snap:
    def __init__(self, suns, planets):
        self.suns, self.planets = suns, planets

    def owned_planets(self, civ):
        return [p for p in self.planets if p.owned]

    def nearest_sun(self, p):
        return p.sun, 0.0


class Hist:
    def __init__(self, ids):
        self.discovered = set(ids)


def main():
    suns = [Sun(i, i * 10) for i in range(7)]            # 0 is home; 5 and 6 are far
    home, held = Planet(1, suns[0], owned=True), Planet(2, suns[1], owned=True)
    cand = [Planet(3, suns[0], ore=1), Planet(4, suns[0], ore=9),
            Planet(5, suns[1], ore=50), Planet(6, suns[2], food=1),
            Planet(7, suns[2], ore=2), Planet(8, suns[6], ore=99)]
    snap = Snap(suns, [home, held] + cand)
    every = Hist(s.id for s in suns)
    ph = {p.id: expand.phase_of(snap, None, p, every) for p in cand}
    assert ph == {3: 3, 4: 3, 5: 1, 6: 2, 7: 2, 8: 0}, ph
    ranked = [t.id for _s, t, _e, _g in
              sorted(((expand.phase_of(snap, None, p, every) * 10**9
                       + expand.phase_value(p), p, 0, 0)
                      for p in cand if ph[p.id]), key=lambda r: -r[0])]
    assert ranked == [4, 3, 7, 6, 5], ranked
    # the rest of a near system waits until every near system is found
    part = Hist([0, 1, 2])
    assert expand.phase_of(snap, None, cand[2], part) == 0
    assert expand.phase_of(snap, None, cand[3], part) == 2
    print('ok')


if __name__ == '__main__':
    main()

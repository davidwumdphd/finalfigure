"""The closed-form axis range against hand-computed values."""


from finalfigure.scales.autorange import Extreme, autorange


def test_pad_overflow_nopad_branch() -> None:
    r = autorange([Extreme(0, 150), Extreme(1, 150)], 200.0)
    assert r == (0.0, 1.0)


def test_mixed_pads_match_comparing_every_pair() -> None:
    import random

    rng = random.Random(5)
    for _ in range(300):
        pads = [0.0, 2.5, rng.uniform(0, 60)]
        extremes = [Extreme(round(rng.gauss(0, 10), 1), rng.choice(pads)) for _ in range(50)]
        slope = lo = hi = 0.0
        for a in extremes:
            for b in extremes:
                room = 300.0 - a.pad_pt - b.pad_pt
                if b.val > a.val and (b.val - a.val) / room > slope:
                    slope = (b.val - a.val) / room
                    lo, hi = a.val - slope * a.pad_pt, b.val + slope * b.pad_pt
        assert autorange(extremes, 300.0) == (lo, hi)

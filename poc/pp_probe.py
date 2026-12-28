"""Feasibility probe: parse a .osu file with rosu-pp-py and inspect
difficulty / performance attributes, incl. per-skill pp decomposition.

Run:  .venv\\Scripts\\python.exe poc\\pp_probe.py
"""

from __future__ import annotations

import time
from pathlib import Path

import rosu_pp_py as rosu

MAP = Path(__file__).resolve().parent.parent / "data" / "2785319.osu"


def main() -> None:
    t0 = time.perf_counter()
    beatmap = rosu.Beatmap(path=str(MAP))
    t1 = time.perf_counter()

    print(f"parsed in {(t1 - t0) * 1000:.1f} ms | suspicious={beatmap.is_suspicious()}")

    # --- difficulty (NM and HDHR) -------------------------------------
    for label, mods in (("NM", 0), ("HDHR", 8 + 16), ("HDDT", 8 + 64)):
        attrs = rosu.Difficulty(mods=mods).calculate(beatmap)
        print(
            f"{label:5s} stars={attrs.stars:6.2f}  aim={attrs.aim:6.2f}  "
            f"speed={attrs.speed:6.2f}  slider_factor={attrs.slider_factor:.3f}  "
            f"speed_notes={attrs.speed_note_count:.0f}"
        )

    # --- performance for a simulated 98% FC ---------------------------
    for label, mods in (("NM", 0), ("HDHR", 8 + 16), ("HDDT", 8 + 64)):
        perf = rosu.Performance(
            mods=mods,
            accuracy=98.0,
            misses=0,
            lazer=False,  # stable-style hitresults
        )
        t0 = time.perf_counter()
        attrs = perf.calculate(beatmap)
        dt = (time.perf_counter() - t0) * 1000
        print(
            f"{label:5s} pp={attrs.pp:7.2f}  aim={attrs.pp_aim:7.2f}  "
            f"speed={attrs.pp_speed:7.2f}  acc={attrs.pp_accuracy:6.2f}  "
            f"({dt:.1f} ms)"
        )

    # --- max pp (100% FC) for the same mods ---------------------------
    diff = rosu.Difficulty(mods=8 + 64).calculate(beatmap)
    max_pp = rosu.Performance(mods=8 + 64).calculate(diff).pp
    print(f"HDDT 100% FC = {max_pp:.2f} pp")

    # --- throughput ---------------------------------------------------
    n = 30
    t0 = time.perf_counter()
    for _ in range(n):
        rosu.Difficulty().calculate(beatmap)
    print(f"difficulty calc: {n / (time.perf_counter() - t0):.1f} maps/s (single thread)")


if __name__ == "__main__":
    main()

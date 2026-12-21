"""Game graphics for the podium image, taken from your own DQMJ3P dump (MainFS/data/Layout).
The textures are Square Enix's: they are not in this repository, extract them where the bot runs.

    python extract_assets.py PATH/TO/MainFS/data/Layout OUT_DIR
"""
import os
import sys

from PIL import Image

from flim import decode
from sarc import sarc

WANTED = {
    "menu/wifi_ranking_battle/upper/gp_select.arc": ["gp_select_00", "gp_select_01", "gp_select_02"],
    "menu/grand_prix/first_place.arc": ["gpx_medal_gold_01", "gpx_medal_gold_00a"],
    "menu/grand_prix/second_place.arc": ["gpx_medal_silver_01", "gpx_medal_silver_00a"],
    "menu/grand_prix/final_round_3p.arc": ["gpx_winner_01"],
    "menu/grand_prix/third_place.arc": ["gpx_medal_bronz_01", "gpx_medal_bronz_00a"],
}
NAMES = {"gpx_medal_gold_01": "medal_1", "gpx_medal_silver_01": "medal_2", "gpx_medal_bronz_01": "medal_3",
         "gpx_medal_gold_00a": "light_1", "gpx_medal_silver_00a": "light_2", "gpx_medal_bronz_00a": "light_3",
         "gpx_winner_01": "winner"}


def main(layout, out):
    os.makedirs(out, exist_ok=True)
    found = {}
    for arc, names in WANTED.items():
        files = sarc(open(os.path.join(layout, arc), "rb").read())
        for n, data in files.items():
            base = os.path.basename(n).rsplit(".", 1)[0]
            if base in names and base not in found:
                found[base] = decode(data)[0]
    missing = [n for names in WANTED.values() for n in names if n not in found]
    if missing:
        raise SystemExit(f"not found: {missing}")
    banner = Image.new("RGBA", (400, 240))
    x = 0
    for k in ("gp_select_00", "gp_select_01", "gp_select_02"):
        banner.paste(found[k], (x, 0))
        x += found[k].width
    banner.crop((0, 0, 400, 120)).save(os.path.join(out, "banner_grade.png"))
    banner.crop((0, 120, 400, 240)).save(os.path.join(out, "banner_limit.png"))
    for k, v in NAMES.items():
        found[k].save(os.path.join(out, v + ".png"))
    print("assets written to", out)


if __name__ == "__main__":
    main(*sys.argv[1:3])

"""Pure-Python curated bank of UTF-8 ASCII/Unicode kaomojis and divider lines."""

import random
from typing import Optional

KAOMOJI_ITEMS: tuple[str, ...] = (
    "φ(*￣0￣)",
    "(～￣▽￣)～",
    "( •̀ ω •́ )✧",
    "(✿◡‿◡)",
    "(❁´◡`❁)",
    "(〃￣︶￣)人(￣︶￣〃)",
    "♪(^∇^*)",
    "ヾ(＠⌒ー⌒＠)ノ",
    r"~~~///(^v^)\\\~~~",
    "(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧",
    "ʕ•ᴥ•ʔ",
    "(ง •_•)ง",
    "(づ｡◕‿‿◕｡)づ",
    "☆*: .｡. o(≧▽≦)o .｡.:*☆",
    "(⌐■_■)",
    r"¯\_(ツ)_/¯",
    "(╯°□°）╯︵ ┻━┻",
    "┬─┬ノ( º _ ºノ)",
)


def random_single_kaomoji(rng: Optional[random.Random] = None) -> str:
    """Returns a single randomly chosen kaomoji from KAOMOJI_ITEMS."""
    chooser = rng if rng is not None else random
    return chooser.choice(KAOMOJI_ITEMS)


def format_kaomoji_line(count: int = 8, rng: Optional[random.Random] = None) -> str:
    """Joins ``count`` randomly selected kaomojis into a continuous divider line."""
    if count <= 0:
        return ""
    chooser = rng if rng is not None else random
    if count <= len(KAOMOJI_ITEMS):
        selected = chooser.sample(KAOMOJI_ITEMS, count)
    else:
        selected = chooser.choices(KAOMOJI_ITEMS, k=count)
    return "".join(selected)

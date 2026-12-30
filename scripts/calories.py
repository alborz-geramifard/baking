#!/usr/bin/env python3
"""Total calories for every recipe, from its ingredients.

Each recipe below lists what goes into it, in grams, read from its note (the ingredient list where the note has
one, otherwise the steps). Each ingredient's kcal per 100 g is in KCAL (USDA-style values). The total covers
everything the recipe makes, so it includes glaze that drips off, syrup left in the bowl and so on. Ranges count
at their middle. Parts or ingredients the recipe marks optional are listed separately (OPTIONAL) and shown as an
extra. Totals are rounded up to the next multiple of 5.

  python3 scripts/calories.py          # print the breakdown
  python3 scripts/calories.py --write  # also save glance.kcal / glance.kcalOptional in recipes.js

The importer keeps "glance", so re-run this when a recipe's ingredients change.
"""
import json
import math
import pathlib
import sys

KCAL = {  # kcal per 100 g
    "butter": 717, "oil": 884,
    "sugar": 387, "brown sugar": 380, "powdered sugar": 389, "sugar substitute": 0,
    "honey": 304, "glucose syrup": 316, "molasses": 290,
    "egg": 143, "egg white": 52, "egg yolk": 322,
    "flour": 364, "cake flour": 362, "cornstarch": 381, "rice flour": 366,
    "baking powder": 53, "baking soda": 0, "salt": 0, "yeast": 325, "gelatin": 335,
    "milk": 61, "heavy cream": 340, "sour cream": 198, "yogurt": 61, "cream cheese": 342, "mascarpone": 429,
    "condensed milk": 321, "evaporated milk": 134,
    "chocolate": 546, "dark chocolate 60-70%": 580, "chocolate chips": 480, "white chocolate": 539,
    "cocoa": 228, "nutella": 539, "biscoff spread": 584, "biscoff biscuits": 484, "biscuits": 484,
    "graham crackers": 430, "oreo": 470, "wafer sheets": 400,
    "walnuts": 654, "hazelnuts": 628,
    "coconut cream": 330, "dried coconut": 660,
    "banana": 89, "raspberries": 52, "raisins": 299, "passion fruit juice": 51,
    "orange juice": 45, "orange zest": 97, "lemon juice": 22, "marmalade": 246,
    "vanilla": 288, "instant coffee": 353, "spices": 300, "sesame": 573,
    "tri-tip": 177, "garlic": 149, "kiwi": 61,  # tri-tip: raw, lean and fat, trimmed
    "water": 0, "rose water": 0, "coffee": 1,
}
EGG, WHITE, YOLK = 50, 33, 17  # grams in one large egg, white, yolk
TSP_VANILLA, TSP_COFFEE, TSP_SPICE, TSP_FLOUR = 4.2, 1.8, 2.5, 3
TBSP = {"butter": 14, "powdered sugar": 8, "rice flour": 10, "sugar": 12.5}

SPONGE = [  # the small chocolate sponge several cakes share
    ("egg", EGG), ("sugar", 52), ("oil", 48), ("flour", 63), ("baking powder", 4), ("cocoa", 10), ("milk", 62)]
def cookie(graham):  # the chocolate-graham cookie layer
    return [("chocolate", 50), ("butter", TBSP["butter"]), ("graham crackers", graham), ("nutella", 19), ("cocoa", 2.5)]
CHOC_NUTELLA_MOUSSE = [("gelatin", 6), ("chocolate", 200), ("nutella", 100), ("heavy cream", 300)]
COCONUT_MOUSSE = [("heavy cream", 360), ("vanilla", TSP_VANILLA), ("powdered sugar", TBSP["powdered sugar"]),
                  ("coconut cream", 60), ("dried coconut", 30)]
MIRROR_GLAZE = [("gelatin", 10.5), ("chocolate", 150), ("heavy cream", 100), ("sugar", 150), ("honey", 150)]
RIBBON = [("chocolate", 100)]

RECIPES = {
    "banana-bread": [
        ("butter", 113), ("brown sugar", 100), ("sugar substitute", 30), ("egg", 2 * EGG), ("flour", 188),
        ("baking soda", 17), ("baking powder", 5), ("banana", 3 * 118), ("sour cream", 123), ("spices", 4.5),
        ("vanilla", 4.2), ("walnuts", 150)],
    "banana-cake": [
        ("butter", 113), ("brown sugar", 100), ("sugar substitute", 30), ("egg", 2 * EGG), ("flour", 170),
        ("baking powder", 4), ("banana", 220), ("sour cream", 123), ("vanilla", TSP_VANILLA), ("spices", TSP_SPICE),
        # banana walnut mousse
        ("banana", 200), ("mascarpone", 225), ("heavy cream", 300), ("sugar", 70), ("gelatin", 8),
        ("vanilla", TSP_VANILLA), ("walnuts", 120),
        # dark chocolate mirror glaze
        ("sugar", 150), ("glucose syrup", 150), ("condensed milk", 100), ("dark chocolate 60-70%", 150), ("gelatin", 10)],
    "biscoff-yemeni-milk-cake-8-8-inch-square": [
        ("butter", 113), ("brown sugar", 100), ("sugar", 30), ("egg", 2 * EGG), ("sour cream", 123),
        ("vanilla", 2 * TSP_VANILLA), ("flour", 170), ("baking powder", 4), ("evaporated milk", 250),
        ("condensed milk", 220), ("heavy cream", 500), ("biscoff spread", 200), ("powdered sugar", 20),
        ("biscoff biscuits", 80)],
    "chocolate-banana-8-inch-round": SPONGE + [("banana", 118)] + cookie(75) + [
        # banana mousse
        ("gelatin", 3.1), ("banana", 160), ("lemon juice", 6), ("sugar", 31), ("milk", 40), ("heavy cream", 187),
        ] + CHOC_NUTELLA_MOUSSE + RIBBON,
    "chocolate-coconut-8-inch-round": SPONGE + [("walnuts", 40)] + cookie(100) + COCONUT_MOUSSE
        + CHOC_NUTELLA_MOUSSE + RIBBON,
    "chocolate-hazelnut-coconut-mousse-cake-5-layers": SPONGE + [("hazelnuts", 40)] + cookie(75)
        + CHOC_NUTELLA_MOUSSE + COCONUT_MOUSSE + [
        # ganache
        ("chocolate", 180), ("heavy cream", 100), ("milk", 100), ("instant coffee", TSP_COFFEE), ("milk", 45),
        ] + RIBBON,
    "chocolate-hazelnut-mocha-mousse-cheesecake-8-inch": [  # the note's ingredient list (its steps use a bit less)
        # dark chocolate: the list's 220 g (cheesecake, mousse) + 20 g (crunch), plus the ganache's 100 g, which the
        # list leaves out though it counts the ganache's cream and butter
        ("oreo", 250), ("butter", 85), ("cream cheese", 680), ("sugar", 140), ("dark chocolate 60-70%", 240 + 100),
        ("sour cream", 180), ("egg", 3 * EGG), ("vanilla", TSP_VANILLA), ("instant coffee", 3.5 * TSP_COFFEE),
        ("wafer sheets", 60), ("nutella", 220), ("gelatin", 5), ("heavy cream", 460)],
    "chocolate-mousse-cake-with-raspberry": SPONGE + [
        ("raspberries", 340), ("sugar", 5 * TBSP["sugar"]), ("lemon juice", 5),
        ("chocolate", 350), ("heavy cream", 261), ("powdered sugar", 15), ("milk", 124),
        ("chocolate", 100)],  # decoration collar, "as needed": counted like the other cakes' 100 g ribbon
    "danish-pastry": [
        ("milk", 280), ("sugar", 144), ("flour", 48), ("butter", 16), ("vanilla", 0.75 * TSP_VANILLA),
        ("flour", 500), ("yeast", 6), ("milk", 210), ("butter", 80), ("sugar", 75), ("egg", 2 * EGG),
        ("vanilla", TSP_VANILLA), ("egg yolk", YOLK), ("milk", 5), ("sesame", 9)],  # sesame: a sprinkle, ~1 tbsp
    "sponge-cake": [
        ("egg", 5 * 56),  # it asks for 63-65 g eggs: ~56 g each without the shell
        ("sugar", 175), ("flour", 225), ("milk", 75), ("baking powder", 5), ("vanilla", 5),
        # coffee cream
        ("heavy cream", 400), ("powdered sugar", 50), ("instant coffee", 4 * TSP_COFFEE), ("vanilla", TSP_VANILLA),
        ("banana", 200), ("walnuts", 80),
        ("cocoa", 2)],  # a dusting
    "entreme-mold-cake": [
        ("instant coffee", 3.5 * TSP_COFFEE), ("butter", 39), ("brown sugar", 35), ("sugar", 45), ("egg", 38),
        ("sour cream", 43), ("vanilla", TSP_VANILLA / 2), ("orange zest", 4), ("orange juice", 174), ("flour", 59),
        ("baking powder", 1), ("hazelnuts", 30), ("biscoff biscuits", 58), ("nutella", 229),
        ("dark chocolate 60-70%", 132), ("gelatin", 10), ("heavy cream", 487)],
    "flour-mousse-cake": [  # the note's ingredient list, plus what only its steps name (coconut, Nutella, walnuts)
        ("heavy cream", 1200), ("vanilla", TSP_VANILLA), ("dark chocolate 60-70%", 650), ("coconut cream", 60),
        ("coffee", 60 + 120), ("egg", 10 * EGG),
        ("sugar", 200 + 75),  # the steps' 200 g (cake) + 75 g (syrup); the list says 250
        ("powdered sugar", 8), ("dried coconut", 30), ("nutella", 85),
        ("walnuts", 40)],  # "add grounded walnut", no amount: ~40 g, as for the walnuts on Chocolate Coconut
    "ginger-cookies": [
        ("butter", 170), ("brown sugar", 230), ("egg", EGG), ("molasses", 93), ("vanilla", TSP_VANILLA),
        ("flour", 250), ("spices", 4 * TSP_SPICE), ("sugar", 25)],  # rolling sugar "as needed": ~2 tbsp
    "orange-coffee-mousse-cake": [
        ("butter", 113), ("brown sugar", 100), ("sugar", 30), ("egg", 2 * EGG), ("flour", 170),
        ("baking powder", 4), ("sour cream", 123), ("instant coffee", 5), ("vanilla", TSP_VANILLA),
        ("orange zest", 6), ("orange juice", 40), ("walnuts", 80),
        ("sugar", 15), ("instant coffee", 1), ("vanilla", TSP_VANILLA), ("orange zest", 2),
        ("heavy cream", 400), ("powdered sugar", 60), ("orange juice", 40), ("gelatin", 4), ("orange zest", 6),
        ("walnuts", 50)],
    "orange-mocha-hazelnut-mousse-cake-8-inch-7-layers": [
        ("butter", 128), ("brown sugar", 100), ("sugar", 50), ("egg", 2 * EGG), ("flour", 170),
        ("baking powder", 4), ("sour cream", 123), ("instant coffee", 11), ("vanilla", 2 * TSP_VANILLA),
        ("orange zest", 17), ("orange juice", 55), ("hazelnuts", 150), ("biscuits", 140), ("nutella", 320),
        ("dark chocolate 60-70%", 280), ("heavy cream", 540), ("gelatin", 6)],
    "passion-chocolate-squares-8x-2x2-inch": [
        # chocolate mousse
        ("gelatin", 3.6), ("chocolate", 120), ("nutella", 60), ("heavy cream", 180),
        # passion fruit mousse (the note offers coconut or banana instead)
        ("gelatin", 3.5), ("passion fruit juice", 75), ("sugar", 30), ("milk", 15), ("heavy cream", 210),
        # cookie layer
        ("chocolate", 37.5), ("butter", 0.75 * TBSP["butter"]), ("graham crackers", 56), ("nutella", 14), ("cocoa", 1.9),
        # sponge
        ("egg", 0.75 * EGG), ("sugar", 39), ("oil", 22.5), ("flour", 47.5), ("baking powder", 3), ("cocoa", 7.5),
        ("milk", 47), ("hazelnuts", 30),
        # mirror glaze
        ("gelatin", 6.4), ("chocolate", 90), ("heavy cream", 60), ("sugar", 90), ("honey", 90)],
    "shirini-nargili-irani-persian-coconut-cookies": [
        ("dried coconut", 125), ("sugar", 200), ("egg white", 100), ("oil", 75), ("lemon juice", 5),
        ("vanilla", 1), ("spices", 0.5), ("rice flour", TBSP["rice flour"])],
    "space-square-cake": [
        ("egg", 1.5 * EGG), ("sugar", 78), ("oil", 72), ("flour", 95), ("baking powder", 6), ("cocoa", 15),
        ("milk", 93), ("hazelnuts", 60),
        ("chocolate", 75), ("butter", 21), ("graham crackers", 112.5), ("nutella", 28.5), ("cocoa", 3.75),
        ("heavy cream", 352), ("vanilla", TSP_VANILLA), ("powdered sugar", 8), ("coconut cream", 60), ("dried coconut", 30),
        ("gelatin", 9), ("chocolate", 300), ("nutella", 150), ("heavy cream", 450),
        # white mirror glaze
        ("gelatin", 7.5), ("white chocolate", 137), ("sugar", 125), ("honey", 120), ("condensed milk", 75),
        ("chocolate", 150), ("chocolate", 50)],  # ribbon, top decoration
    "walnut-persian-cookie": [
        ("walnuts", 300), ("brown sugar", 200), ("egg white", 3 * WHITE), ("spices", 1), ("vanilla", 1),
        ("rice flour", TBSP["rice flour"])],
    "walnut-raisin-bundt-cake": [
        ("flour", 240 + TSP_FLOUR), ("baking powder", 6), ("egg", 3 * EGG), ("brown sugar", 150), ("oil", 120),
        ("yogurt", 120), ("vanilla", TSP_VANILLA), ("walnuts", 100), ("raisins", 100),
        ("sugar", 30), ("instant coffee", TSP_COFFEE)],
    "chocolate-coffee-banana-walnut-cake-3-layers": [
        ("butter", 113), ("brown sugar", 100), ("sugar", 30), ("egg", 2 * EGG), ("flour", 170),
        ("baking powder", 4), ("sour cream", 123), ("instant coffee", 6), ("vanilla", TSP_VANILLA), ("walnuts", 80),
        ("sugar", 15), ("instant coffee", TSP_COFFEE), ("vanilla", TSP_VANILLA),
        ("heavy cream", 400), ("powdered sugar", 60), ("banana", 95), ("walnuts", 45)],
    "walnute-sponge-coffee-cake": [
        ("egg", 300), ("sugar", 250), ("cake flour", 130), ("cornstarch", 20), ("baking powder", 5.5),
        ("vanilla", 5), ("instant coffee", 8.5), ("heavy cream", 220), ("butter", 20), ("walnuts", 70)],
    "smoked-tri-tip": [
        ("tri-tip", 1814), ("kiwi", 105), ("oil", 40), ("orange zest", 6), ("salt", 9),
        ("spices", 7 + 9 + 5 + 5 + 2 + 1 + 1),  # pepper, garlic and onion powder, paprika, rosemary, cayenne, butter's pepper
        ("butter", 3 * TBSP["butter"]), ("garlic", 9)],
}

OPTIONAL = {  # (label, ingredients) for parts the recipe marks optional
    "banana-bread": [("chocolate chips", [("chocolate chips", 100)])],
    "biscoff-yemeni-milk-cake-8-8-inch-square": [("whole biscuits", [("biscoff biscuits", 9 * 7.5)])],  # 8-10, 7.5 g each
    "chocolate-banana-8-inch-round": [("mirror glaze", MIRROR_GLAZE)],
    "chocolate-coconut-8-inch-round": [("mirror glaze", MIRROR_GLAZE)],
    "chocolate-hazelnut-coconut-mousse-cake-5-layers": [("mirror glaze", MIRROR_GLAZE)],
    "chocolate-hazelnut-mocha-mousse-cheesecake-8-inch": [("hazelnuts", [("hazelnuts", 20)])],
    "entreme-mold-cake": [("extra cream", [("heavy cream", 13)])],
    "orange-coffee-mousse-cake": [("marmalade", [("marmalade", 90)])],
}


def kcal(items):
    return sum(KCAL[name] * g / 100 for name, g in items)


def up5(x):
    return int(math.ceil(round(x, 6) / 5) * 5)


def main():
    path = pathlib.Path(__file__).resolve().parent.parent / "recipes.js"
    text = path.read_text()
    head, body = text.split("window.RECIPES = ", 1)
    data = json.loads(body.rstrip().rstrip(";"))
    ids = {r["id"] for r in data}
    missing = ids - RECIPES.keys()
    if missing:
        sys.exit(f"no ingredients listed for: {', '.join(sorted(missing))}")
    for r in data:
        items = RECIPES[r["id"]]
        unknown = {n for n, _ in items} - KCAL.keys()
        if unknown:
            sys.exit(f"{r['id']}: no kcal value for {', '.join(sorted(unknown))}")
        total = up5(kcal(items))
        extras = [[label, up5(kcal(part))] for label, part in OPTIONAL.get(r["id"], [])]
        top = sorted(((n, KCAL[n] * g / 100) for n, g in items), key=lambda x: -x[1])
        merged = {}
        for n, k in top:
            merged[n] = merged.get(n, 0) + k
        big = ", ".join(f"{n} {round(k)}" for n, k in sorted(merged.items(), key=lambda x: -x[1])[:3])
        extra = "".join(f"  (+{k} {label})" for label, k in extras)
        print(f"{total:>6} kcal  {r['title']}{extra}\n              largest: {big}")
        g = r.setdefault("glance", {})
        g["kcal"] = total
        if extras:
            g["kcalOptional"] = extras
        else:
            g.pop("kcalOptional", None)
    if "--write" in sys.argv:
        path.write_text(head + "window.RECIPES = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n")
        print(f"saved to {path.name}")


if __name__ == "__main__":
    main()

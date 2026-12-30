#!/usr/bin/env python3
"""Import baking recipes into recipes.js for the Baking with Alborz page.

Two sources are supported:

  1. Straight from the Apple Notes app (macOS):
       python3 scripts/import_notes.py --list-folders
       python3 scripts/import_notes.py --notes-folder "Baking"
       python3 scripts/import_notes.py --notes-folder "iCloud / Dessert"
     A folder can be given by name alone or as "Account / Folder", exactly as
     --list-folders prints it. Spaces are fine, quoted or not.
     The first run asks macOS for permission to let Terminal control Notes; click OK.

  2. A directory of exported notes (.html, .htm, .txt or .md files), e.g. from
     Notes' File > Export, or a tool such as "Exporter" from the App Store:
       python3 scripts/import_notes.py --dir ~/Desktop/BakingNotes

Each note's text is kept exactly as written (formatting, line breaks, lists),
so the page shows the instructions the same way they appear in Notes.

Pictures in a note are saved as JPEGs in images/recipes/ and the first one
becomes the recipe's photo. Notes that aren't recipes can be left out with
--exclude "part of the title" (repeatable), on top of DEFAULT_EXCLUDE below.
"""
import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "recipes.js"
# Notes kept in the recipe folder that shouldn't be published (non-recipes and removed recipes);
# always skipped. Whole title, ignoring case, punctuation/dash style and extra spaces.
DEFAULT_EXCLUDE = [
    "Dessert Tricks", "Opera Cake - Louise Lindberg",
    # Not recipes: personal notes that live in the same Notes folder.
    "Australia Trip", "Less shakiness on videos (up down, left, right)",
]


def title_key(title):
    return " ".join(re.sub(r"[\W_]+", " ", title.lower()).split())


# Published names for notes whose Apple Notes title is only a working name. Keyed by the note's
# title (matched like DEFAULT_EXCLUDE); the note itself can keep its old title. The old link
# (#/recipe/<old-slug>) keeps working through the recipe's "aliases".
TITLE_RENAMES = {
    "New 5 layer cake": "Chocolate Hazelnut Coconut Mousse Cake (5 Layers)",
}


def renamed(title):
    return next((new for old, new in TITLE_RENAMES.items() if title_key(old) == title_key(title)), title)


# Every step names how much of each ingredient it uses, so nobody has to look back at the list mid-bake.
# Notes whose steps left an amount out get it filled in here, keyed by published title (matched like
# DEFAULT_EXCLUDE): each pair is (text in the imported note, text to show; "" drops it), applied after
# standardize_units.
# A pair whose text isn't in the note (e.g. the note was fixed in Apple Notes) is skipped.
_G = '<span style="font-size: 20px">'


def _b(t):  # bold amount inside a 20px ginger-cookies step, like the note's own bold times
    return f'</span><b>{_G}{t}</span></b>{_G}'


_O = '<span style="font-size: 20px">'  # the Orange Mocha note's step text


def _o(t):  # bold text in the same note
    return f"<b>{_O}{t}</span></b>"


STEP_AMOUNTS = {
    "Banana Cake": [
        ("200 g ,mashed banana (2 medium)", "200 g mashed banana (2 medium)"),
    ],
    "Ginger Cookies": [
        (f"{_G}Mix the softened butter and brown sugar until",
         f"{_G}Mix {_b('1½ sticks (170 g)')} softened butter and {_b('¾ cup (230 g)')} brown sugar until"),
        (f"{_G}Add the egg, molasses, and vanilla extract.",
         f"{_G}Add {_b('1')} egg, {_b('⅓ cup (93 g)')} molasses, and {_b('1 tsp')} vanilla extract."),
        (f"{_G}In a separate bowl, whisk together the flour, ginger, cinnamon, baking soda, cloves, nutmeg if using, and salt.",
         f"{_G}In a separate bowl, whisk together {_b('2 cups (250 g)')} flour, {_b('2 tsp')} ginger, {_b('1 tsp')} cinnamon, "
         f"{_b('1 tsp')} baking soda, {_b('½ tsp')} cloves, {_b('½ tsp')} nutmeg if using, and {_b('¼ tsp')} salt."),
        (f"{_G}Roll each portion in granulated sugar",
         f"{_G}Roll each portion in granulated sugar (as much as you need to coat it)"),
    ],
    "Orange Coffee Mousse Cake": [
        (">Fold in the chopped walnuts.<", ">Fold in the 80 g chopped toasted walnuts.<"),
        (">Fold in 1 tbsp (6 g) orange zest.<", ">Fold in 1 tbsp (6 g) orange zest and 50 g finely chopped toasted walnuts.<"),
        (">Spread a thin layer of orange marmalade on each layer (optional).<",
         ">Spread a thin layer of orange marmalade on each layer, 80–100 g in total (optional).<"),
    ],
    "Chocolate Coffee Banana Walnut Cake - 3 layers": [
        (">Fold in the chopped walnuts.<", ">Fold in the 80 g chopped toasted walnuts.<"),
        (">Mash 1 medium banana until completely smooth.<", ">Mash 1 medium banana (90–100 g) until completely smooth.<"),
    ],
    "Walnut–Raisin Bundt Cake": [
        (">toasted walnuts<", ">100 g toasted walnuts<"),
        (">soaked raisins. Pat dry<", ">100 g soaked raisins. Pat dry<"),
        # the syrup's water and sugar are one step's ingredients, not steps of their own
        ('<span style="font-size: 22px">Heat and dissolve:</span></li>\n<li><b><span style="font-size: 22px">120 g (1/2 cup) water</span></b><span style="font-size: 22px"><br></span></li>\n<li><b><span style="font-size: 22px">2 tbsp sugar</span></b><span style="font-size: 22px">then add </span>',
         '<span style="font-size: 22px">Heat and dissolve:</span></li>\n<ul>\n<li><b><span style="font-size: 22px">120 g (1/2 cup) water</span></b></li>\n<li><b><span style="font-size: 22px">2 tbsp sugar</span></b></li>\n</ul>\n<li><span style="font-size: 22px">Then add </span>'),
    ],
    "Orange Mocha Hazelnut Mousse Cake (8-inch, 7 Layers)": [
        # The ganache goes over the frozen, unmolded cake, so it drips down the sides.
        (f'{_O}Refrigerate for at least </span>{_o("6 hours")}{_O}, preferably overnight, or freeze for </span>{_o("30-45 minutes")}{_O} until fully firm.',
         f'{_O}Freeze for at least </span>{_o("6 hours")}{_O}, preferably overnight, until frozen solid.'),
        (f"<li>{_O}Pour the ganache evenly over the chilled cake and smooth the surface.</span></li>",
         f"<li>{_O}Take the cake out of the freezer only when the ganache is ready. Remove the ring, peel off the acetate and set the cake on a wire rack over a tray.</span></li>\n"
         f"<li>{_O}Spoon a little ganache over the edge as a test drip. If it runs straight to the bottom, let the ganache cool a few minutes more; if it barely moves, warm it slightly.</span></li>\n"
         f"<li>{_O}Spoon ganache around the top edge, nudging it over in places so it drips down the sides and the layers still show. Pour the rest in the center and smooth the top right away: it sets within minutes on the frozen cake.</span></li>"),
        (f'<li>{_O}Refrigerate for at least </span>{_o("1 hour")}{_O} before unmolding.</span></li>\n', ""),
        (f"{_O}Garnish with additional", f"{_O}Before the ganache sets, garnish with additional"),
        (f"{_O}Refrigerate overnight before serving.", f"{_O}Refrigerate overnight to thaw."),
        (f'{_o("24 hours")}{_O}.</span></li>\n',
         f'{_o("24 hours")}{_O}.</span></li>\n<li>{_O}Take the cake out of the fridge </span>{_o("4 hours")}{_O} before serving.</span></li>\n'),
    ],
    "Walnute Sponge Coffee Cake": [
        ("Add coffee mixture + vanilla and mix", "Add coffee mixture + 5 g (1 tsp) vanilla and mix"),
        ("Sift together 130 g cake flour + baking powder", "Sift together 130 g cake flour + 20 g cornstarch + baking powder"),
    ],
    "Chocolate Coconut - 8 Inch Round": [
        (">Put walnut on top<", ">Put 4 walnut halves on top<"),
    ],
    "Flour Mousse Cake": [
        (">Mix (machine) egg whites, medium speed", ">Mix (machine) egg whites (10), medium speed"),
        # No walnuts in this cake: the mousse is plain dark chocolate, so its walnut step goes.
        (">Dark/Walnut Mousse (2 days in advance):<", ">Dark Chocolate Mousse (2 days in advance):<"),
        ('<li><span style="font-size: 16px">Add grounded walnut to the mix </span></li>\n', ""),
    ],
}


def add_step_amounts(title, body):
    """Fill in the amounts a note's steps leave out (see STEP_AMOUNTS)."""
    for name, fixes in STEP_AMOUNTS.items():
        if title_key(name) == title_key(title):
            for old, new in fixes:
                if old in body and not (new and new in body):  # an empty "new" drops the text
                    body = body.replace(old, new, 1)
    return body


EXTRA_EXCLUDE = []  # filled from --exclude: leave out notes whose title contains any of these


def is_recipe(title):
    key = title_key(title)
    if key in {title_key(t) for t in DEFAULT_EXCLUDE} or any(title_key(x) in key for x in EXTRA_EXCLUDE if title_key(x)):
        print(f"Skipped (excluded): {title.strip()}")
        return False
    return True

JXA_LIST = r"""
function run() {
  const Notes = Application('Notes');
  const out = [];
  Notes.accounts().forEach(acc => acc.folders().forEach(f => {
    out.push(acc.name() + ' / ' + f.name() + '  (' + f.notes().length + ' notes)');
  }));
  return out.join('\n');
}
"""

JXA_EXPORT = r"""
function run(argv) {
  const norm = s => String(s).replace(/\s+/g, ' ').trim().toLowerCase();
  const wantAcc = norm(argv[0] || '');
  const wantFolder = norm(argv[1] || '');
  const Notes = Application('Notes');
  const out = [];
  Notes.accounts().forEach(acc => acc.folders().forEach(f => {
    if (norm(f.name()) !== wantFolder) return;
    if (wantAcc && norm(acc.name()) !== wantAcc) return;
    f.notes().forEach(n => {
      out.push({
        title: n.name(),
        body: n.body(),
        created: n.creationDate().toISOString(),
        modified: n.modificationDate().toISOString(),
      });
    });
  }));
  return JSON.stringify(out);
}
"""


def osascript(script, *args):
    res = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, *args],
                         capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit("Could not read Apple Notes:\n" + res.stderr.strip() +
                 "\n(Check System Settings > Privacy & Security > Automation and allow your terminal to control Notes.)")
    return res.stdout.strip()


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def drop_title_line(body, title):
    """Apple Notes puts the note's title as the first line of the body; the page shows it as a heading already."""
    m = re.match(r"\s*<(div|h1|h2|h3|p)\b[^>]*>(.*?)</\1>\s*", body, re.S | re.I)
    if m and strip_tags(m.group(2)) == title.strip():
        body = body[m.end():]
        body = re.sub(r"^\s*<div>\s*<br\s*/?>\s*</div>\s*", "", body, flags=re.I)  # blank line after title
    return body


# Notes write the same unit many ways ("1 Tbsp", "2 tablespoons", "75 Gr", "62 grams", "100g").
# After a quantity, each is rewritten to one standard short form, with a space before it.
_QTY = r"(\d+(?:[.,/]\d+)?|[½¼¾⅓⅔⅛])"
UNIT_FORMS = [
    ("tbsp", r"tablespoons?|table\s?spoons?|tbsps?|tbs|tbl"),
    ("tsp", r"teaspoons?|tea\s?spoons?|tsps?"),
    ("g", r"grams?|grs?|gms?|g"),
    ("kg", r"kilograms?|kilos?|kgs?"),
    ("ml", r"millilit(?:er|re)s?|mls?"),
]
UNIT_RES = [(std, re.compile(_QTY + r"(\s*(?:(?:-|–|to)\s*" + _QTY + r"\s*)?)(?:" + forms + r")(?![A-Za-z])", re.I))
            for std, forms in UNIT_FORMS]


def standardize_units(body):
    """Write measurements one way in every recipe: tbsp, tsp, g, kg, ml (e.g. "1 Tbsp" -> "1 tbsp", "75 Gr" -> "75 g").

    Only text between HTML tags is touched, and only a unit that follows a number, so words like "spoon" stay."""
    def fix(text):
        for std, rx in UNIT_RES:
            text = rx.sub(lambda m: m.group(1) + (m.group(2).rstrip() or "") + " " + std, text)
        return text
    return "".join(part if part.startswith("<") else fix(part) for part in re.split(r"(<[^>]*>)", body))


# A note may give the recipe in English, then a line of "=====", then the same recipe in Farsi.
# The site shows recipes in English only, so the divider and everything after it is dropped.
DIVIDER_RE = re.compile(r"<(div|p|h[1-6])\b[^>]*>(?:\s*<[^>]+>)*\s*={3,}\s*(?:<[^>]+>\s*)*</\1>", re.I)
BLANK_TAIL_RE = re.compile(r"(?:\s*<div>(?:\s*<[^>]+>)*\s*<br\s*/?>\s*(?:</[^>]+>\s*)*</div>)+\s*$", re.I)
PERSIAN_RE = re.compile("[\u0600-\u06FF]")


def drop_farsi_translation(body):
    """Keep only the English recipe when a "=====" line splits it from a Farsi copy."""
    m = DIVIDER_RE.search(body)
    if not m:
        return body
    rest = strip_tags(body[m.end():])
    letters = [c for c in rest if c.isalpha()]
    if not letters or sum(bool(PERSIAN_RE.match(c)) for c in letters) < len(letters) / 2:
        return body  # not a Farsi translation: leave the note alone
    return BLANK_TAIL_RE.sub("", body[:m.start()]) + "\n"


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")


def clean_title(title):
    """Note titles often start with an emoji (e.g. "🎂Walnut Cake"); the page shows plain names."""
    return " ".join(EMOJI_RE.sub(" ", title).split())


def slugify(s, taken):
    base = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "recipe"
    slug, i = base, 2
    while slug in taken:
        slug, i = f"{base}-{i}", i + 1
    taken.add(slug)
    return slug


def parse_folder(spec):
    """Turn what the user typed into (account, folder).

    Accepts "Dessert", "iCloud / Dessert" or "iCloud/Dessert", and also a line
    pasted straight from --list-folders, e.g. "iCloud / Dessert  (12 notes)".
    Returns account "" when no account was given (match the folder in any account).
    """
    spec = re.sub(r"\s*\(\d+ notes?\)\s*$", "", spec)
    spec = re.sub(r"\s+", " ", spec).strip()
    if "/" in spec:
        acc, folder = spec.split("/", 1)
        return acc.strip(), folder.strip()
    return "", spec


def from_notes(spec):
    account, folder = parse_folder(spec)
    raw = json.loads(osascript(JXA_EXPORT, account, folder) or "[]")
    if not raw and account:
        # Maybe the folder's own name contains a "/": try the whole thing as a folder name.
        raw = json.loads(osascript(JXA_EXPORT, "", re.sub(r"\s+", " ", spec).strip()) or "[]")
    if not raw:
        where = f'"{folder}" in account "{account}"' if account else f'"{folder}"'
        sys.exit(f"No notes found in a folder named {where}. Folders available:\n" + osascript(JXA_LIST))
    return [{"title": n["title"].strip(), "body": drop_title_line(n["body"], n["title"]),
             "created": n["created"][:10], "modified": n["modified"][:10]}
            for n in raw if is_recipe(n["title"])]


ICLOUD_DRIVE = Path("~/Library/Mobile Documents/com~apple~CloudDocs").expanduser()


def resolve_dir(spec):
    """Find the export folder, allowing spaces and a few shorthands.

    "iCloud / Dessert" or "iCloud Drive/Dessert" is taken to mean the Dessert
    folder in iCloud Drive (~/Library/Mobile Documents/com~apple~CloudDocs).
    """
    path = Path(spec.strip()).expanduser()
    if path.is_dir():
        return path
    m = re.match(r"\s*iCloud(?:\s+Drive)?\s*/\s*(.*)$", spec, re.I)
    if m:
        rest = "/".join(part.strip() for part in m.group(1).split("/"))
        cand = ICLOUD_DRIVE / rest
        if cand.is_dir():
            return cand
    sys.exit(f"Not a directory: {path}\n(If the path has spaces, put it in quotes, "
             f'e.g. --dir "~/Library/Mobile Documents/com~apple~CloudDocs/Dessert".)')


def from_dir(spec):
    path = resolve_dir(spec)
    recipes = []
    for f in sorted(path.rglob("*")):
        ext = f.suffix.lower()
        if ext not in {".html", ".htm", ".txt", ".md"}:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        title = f.stem
        if ext in {".html", ".htm"}:
            t = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
            if t and strip_tags(t.group(1)):
                title = strip_tags(t.group(1))
            b = re.search(r"<body[^>]*>(.*)</body>", text, re.S | re.I)
            body = b.group(1) if b else text
            body = drop_title_line(body, title)
        else:
            lines = text.replace("\r\n", "\n").split("\n")
            first = lines[0].lstrip("# ").strip() if lines else ""
            if first:
                title = first
                lines = lines[1:]
                while lines and not lines[0].strip():
                    lines = lines[1:]
            body = "\n".join(lines).rstrip()  # plain text: shown with its line breaks untouched
        if not is_recipe(title):
            continue
        st = f.stat()
        recipes.append({"title": title, "body": body, "base": f.parent,
                        "created": date.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime)).isoformat(),
                        "modified": date.fromtimestamp(st.st_mtime).isoformat()})
    if not recipes:
        sys.exit(f"No .html/.htm/.txt/.md files found in {path}")
    return recipes


KEPT_FIELDS = ("section", "description", "size", "layers", "drawing", "credits", "creditsIntro", "glance", "instagram", "leadPhoto", "video")  # written by hand in recipes.js, not in the notes


def existing_recipes(out):
    """The recipes list already in recipes.js, or [] if there is none.

    Read from after "window.RECIPES =", not from the first "[": the header comments contain brackets too."""
    try:
        text = out.read_text(encoding="utf-8")
        start = text.index("[", text.index("window.RECIPES"))
        return json.loads(text[start:text.rindex("]") + 1])
    except (OSError, ValueError):
        return []


def manual_recipes(out):
    """Recipes written by hand in recipes.js ("manual": true), e.g. one taken from a video rather than a note.

    They have no note to come from, so re-importing keeps them as they are (unless a note now has the same title)."""
    return [r for r in existing_recipes(out) if isinstance(r, dict) and r.get("manual")]


def existing_extras(out):
    """Hand-written fields already in recipes.js (card description, pan size, layer count, source credits, checked ingredient count and times, Instagram photos), keyed by
    lower-cased title.

    Notes don't carry these, so re-importing keeps the ones written by hand."""
    try:
        return {clean_title(str(r.get("title", ""))).lower(): {k: r[k] for k in KEPT_FIELDS if r.get(k)}
                for r in existing_recipes(out)}
    except (TypeError, AttributeError):
        return {}


IMG_RE = re.compile(r"""(<img\b[^>]*?\ssrc\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
DATA_RE = re.compile(r"data:image/([\w.+-]+);base64,(.*)", re.I | re.S)
PHOTO_MAX = 1200  # longest side, in pixels, of the photos saved for the page


def save_photo(raw, ext, dest_stem):
    """Write one picture next to the page, as a web-sized JPEG when macOS `sips` is available.

    Notes keeps photos as multi-megabyte PNG/HEIC; browsers can't show HEIC and the page
    would be slow with the originals. Without sips the original bytes are kept as they are.
    Returns the file written.
    """
    ext = {"jpeg": "jpg", "svg+xml": "svg"}.get(ext.lower(), ext.lower())
    if shutil.which("sips") and ext not in {"gif", "svg"}:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / f"in.{ext}"
            src.write_bytes(raw)
            dest = dest_stem.with_suffix(".jpg")
            res = subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82",
                                  "-Z", str(PHOTO_MAX), str(src), "--out", str(dest)],
                                 capture_output=True, text=True)
            if res.returncode == 0 and dest.exists():
                return dest
    dest = dest_stem.with_suffix("." + ext)
    dest.write_bytes(raw)
    return dest


def extract_photos(r, slug, img_dir, page_dir):
    """Move the note's pictures out of the HTML into image files and point the note at them.

    Embedded pictures (data: URIs from Apple Notes) and pictures next to an exported note
    are saved as images/recipes/<slug>.jpg, <slug>-2.jpg, ...; web links are left as they are.
    The first picture becomes the recipe's "image", shown on its card and at the top of its page.
    """
    found, saved = [], [0]

    def swap(m):
        src = html.unescape(m.group(3)).strip()
        raw = ext = None
        d = DATA_RE.match(src)
        if d:
            try:
                raw, ext = base64.b64decode(re.sub(r"\s+", "", d.group(2))), d.group(1)
            except ValueError:
                return m.group(0)
        elif re.match(r"https?:", src, re.I):
            found.append(src)
            return m.group(0)
        elif r.get("base") and not re.match(r"[a-z][\w+.-]*:", src, re.I):
            f = (Path(r["base"]) / unquote(src.split("?")[0])).resolve()
            if f.is_file():
                raw, ext = f.read_bytes(), f.suffix.lstrip(".") or "jpg"
        if raw is None:
            return m.group(0)
        saved[0] += 1
        n = saved[0]
        dest = save_photo(raw, ext, img_dir / (slug if n == 1 else f"{slug}-{n}"))
        rel = os.path.relpath(dest, page_dir).replace(os.sep, "/")
        found.append(rel)
        return f"{m.group(1)}{m.group(2)}{html.escape(rel)}{m.group(2)}"

    r["body"] = IMG_RE.sub(swap, r["body"])
    if found:
        r["image"] = found[0]


def write(recipes, out):
    taken = set()
    for r in recipes:
        r["title"] = clean_title(r["title"])
        if renamed(r["title"]) != r["title"]:
            r["aliases"] = [slugify(r["title"], set())]
            r["title"] = renamed(r["title"])
        r["body"] = add_step_amounts(r["title"], standardize_units(drop_farsi_translation(r["body"])))
    recipes.sort(key=lambda r: r["title"].lower())
    kept = existing_extras(out)
    data = []
    for r in recipes:
        item = {"id": slugify(r["title"], taken), "title": r["title"]}
        item.update(kept.get(r["title"].strip().lower(), {}))
        item.update(r)
        data.append(item)
    have = {r["title"].strip().lower() for r in data}
    for m in manual_recipes(out):
        if m.get("title", "").strip().lower() not in have:
            taken.add(m["id"])
            data.append(m)
    data.sort(key=lambda r: r["title"].lower())
    page_dir = out.resolve().parent
    img_dir = page_dir / "images" / "recipes"
    if img_dir.is_dir():  # this folder belongs to the importer: start fresh so removed notes leave no photos behind
        shutil.rmtree(img_dir)
    img_dir.mkdir(parents=True, exist_ok=True)
    for r in data:
        if r.get("manual"):
            continue  # hand-written: its pictures live outside images/recipes (e.g. images/videos)
        extract_photos(r, r["id"], img_dir, page_dir)
        r.pop("base", None)
    out.write_text("// Generated by scripts/import_notes.py. Re-run the script to refresh.\n"
                   "// Add a \"description\" to any recipe for its card blurb (about the recipe, not its ingredients);\n"
                   "// Add \"layers\" for a layered cake's layer pill: {\"stack\": every layer bottom to top once the sponge is\n"
                   "// sliced, fillings and toppings included; \"extra\": layers a third sponge slice adds (gives a range);\n"
                   "// \"note\": what isn't counted, e.g. a glaze; \"image\": an illustrated slice in images/layers/}. The page counts the list.\n"
                   "// Add \"drawing\" for a bake without layers: {\"image\": an illustrated cutaway in images/layers/, \"parts\": its labels, top to bottom}.\n"
                   "// Add \"credits\" to a recipe adapted from someone else's: a list of\n"
                   "// {\"name\", \"url\", \"icon\", \"note\"} (icon = a file in images/sources/).\n"
                   "// Add \"glance\" for a checked ingredient count and total time: {\"ingredients\": how many different\n"
                   "// ingredients, \"hands\": minutes of manual work, \"cook\" and \"wait\": lists of [step, minutes]}. The page\n"
                   "// adds them up; without it, it estimates both from the note. Re-check it when the note changes.\n"
                   "// glance.kcal (calories for the whole recipe) and kcalOptional come from scripts/calories.py.\n"
                   "// Add \"size\" (e.g. \"6×6 inch square\") for the size pill of a cake whose title doesn't give its pan size.\n"
                   "// Add \"instagram\" for photos from Instagram: a list of {\"url\" (the post), \"date\", \"photos\"} (photos =\n"
                   "// files in images/instagram/). Its first photo becomes the recipe's photo, ahead of the note's own picture\n"
                   "// (add \"leadPhoto\": \"note\" to keep the note's own picture in front).\n"
                   "// Add \"video\" for a video of the recipe: {\"url\", \"by\", \"date\", \"poster\" (a file in images/videos/)}.\n"
                   "// A recipe with \"manual\": true is written by hand (no note) and kept as it is when the script is re-run.\n"
                   "// Add \"section\": \"savory\" to put a recipe in the Savory section, under the bakes.\n"
                   "// sections, descriptions, sizes, layers, drawings, credits, glance, instagram, leadPhoto and video are kept when the script is re-run.\n"
                   "window.RECIPES = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n",
                   encoding="utf-8")
    print(f"Wrote {len(data)} recipes to {out}")
    for r in data:
        print("  •", r["title"], "" if r.get("image") else "(no photo: a drawn cake is shown instead)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    # nargs="+" so an unquoted name with spaces (e.g. iCloud / Dessert) still arrives as one value.
    src.add_argument("--notes-folder", nargs="+", metavar="FOLDER",
                     help='Apple Notes folder holding your recipes, e.g. "Baking" or "iCloud / Dessert"')
    src.add_argument("--dir", nargs="+", metavar="PATH",
                     help="directory of exported notes (.html/.txt/.md); spaces are fine")
    src.add_argument("--list-folders", action="store_true", help="list Apple Notes folders and exit")
    ap.add_argument("--exclude", action="append", default=[], metavar="TITLE",
                    help='leave out notes whose title contains this text (repeatable), e.g. --exclude "Trip"')
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"output file (default: {DEFAULT_OUT.name})")
    a = ap.parse_args()
    EXTRA_EXCLUDE.extend(a.exclude)
    if a.list_folders:
        print(osascript(JXA_LIST))
        return
    if a.notes_folder:
        recipes = from_notes(" ".join(a.notes_folder))
    else:
        recipes = from_dir(" ".join(a.dir))
    write(recipes, a.out)
    # small copies of the (new) photos for the cards; skipped quietly if Pillow isn't installed
    try:
        import make_thumbs
        make_thumbs.main()
    except ImportError:
        print("Tip: pip install pillow, then run python3 scripts/make_thumbs.py for the card thumbnails.")


if __name__ == "__main__":
    main()

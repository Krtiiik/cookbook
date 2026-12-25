import importlib.util
import json
import re
import shutil
import sys
import textwrap
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = _load("cookbook_build", "build.py")
import_photo = _load("cookbook_import_photo", "import_photo.py")

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 400"></svg>'
RECIPE = """
---
title: Polévka
summary: Jednoduchá polévka.
status: {status}
servings: 4
time_active_min: 10
time_total_min: 40
difficulty: easy
cuisine: czech
groups: [{groups}]
ingredient_groups:
  - items:
{items}
changes:
  - {{ date: 2026-11-20, note: "První verze." }}
---
## Postup

1. Uvař [[stock|vývar]] a [[duseni]].
2. Osol.

## Poznámky

Poznámka.
"""


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")


def add_recipe(root, slug="polevka", status="draft", groups="polevky",
               items="      - { qty: 2, unit: lzice, item: cibule }\n      - { qty: 500, unit: ml, item: stock }"):
    write(root, f"content/recepty/{slug}.md", RECIPE.format(status=status, groups=groups, items=items))


@pytest.fixture
def site_root(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "data", tmp_path / "data")
    write(tmp_path, "catalog/metody.yaml", """
        - { slug: duseni, title: Dušení, summary: Pomalu., category: moist-heat }
        - { slug: hnednuti-masa, title: Hnědnutí, summary: Kůrka., category: dry-heat }
    """)
    write(tmp_path, "catalog/suroviny.yaml", """
        - { slug: cibule, title: Cibule, summary: Ostrá., category: vegetables, animal: none, season: all-year }
        - { slug: maslo, title: Máslo, summary: Tuk., category: fats, animal: dairy, season: all-year, allergens: [milk] }
        - { slug: bones, title: Kosti, summary: Na vývar., category: meat, animal: meat, season: [10, 11] }
        - { slug: celer, title: Celer, summary: Vůně., category: vegetables, animal: none, season: [9, 10], allergens: [celery] }
    """)
    write(tmp_path, "catalog/vybaveni.yaml", "[]\n")
    write(tmp_path, "catalog/reseni-problemu.yaml", "[]\n")
    write(tmp_path, "catalog/skupiny.yaml", """
        - { slug: zaklady, kind: course, title: Základy }
        - { slug: polevky, kind: course, title: Polévky }
    """)
    write(tmp_path, "banners/_planned.svg", SVG)
    write(tmp_path, "banners/duseni.svg", SVG)
    write(tmp_path, "content/metody/duseni.md", "Dusí se [[hnednuti-masa|po opečení]].\n")
    write(tmp_path, "content/recepty/stock.md", RECIPE.format(
        status="draft", groups="zaklady",
        items="      - { qty: 1, unit: kg, item: bones }\n      - { qty: 100, unit: g, item: celer }",
    ).replace("[[stock|vývar]] a ", ""))
    return tmp_path


def render(root: Path, tmp_path: Path) -> Path:
    out = tmp_path / "out"
    build.render_site(build.load_site(root), out, ROOT / "templates", ROOT / "static", tmp_path / "cache")
    return out


def problems(root: Path) -> str:
    with pytest.raises(build.BuildError) as e:
        build.load_site(root)
    return "\n".join(e.value.problems)


# ---------------------------------------------------------------- loading and checks


def test_explainer_is_written_only_when_its_file_exists(site_root):
    site = build.load_site(site_root)
    assert site.pages["duseni"].written
    assert not site.pages["hnednuti-masa"].written
    assert [p.slug for p in site.sections[0].pages] == ["duseni", "hnednuti-masa"]


def test_the_build_lists_every_problem_at_once(site_root):
    add_recipe(site_root, items="      - { qty: 2, unit: cup, item: cibule }\n      - { qty: 1, unit: g, item: ghost }")
    write(site_root, "content/metody/duseni.md", "See [[nowhere]].\n")
    text = problems(site_root)
    assert "unknown unit cup" in text  # US units are for the converter only
    assert "links to unknown [[nowhere]]" in text


def test_unknown_ingredient_and_group_fail(site_root):
    add_recipe(site_root, groups="polevky, ghosts", items="      - { qty: 1, unit: g, item: ghost }")
    text = problems(site_root)
    assert "unknown group ghosts" in text
    assert "ingredient ghost is not in catalog/suroviny.yaml" in text


def test_a_tested_recipe_needs_a_photo(site_root):
    add_recipe(site_root, status="tested")
    assert "a tested recipe needs a photo photos/polevka.webp" in problems(site_root)


def test_slugs_are_unique_across_recipes_and_explainers(site_root):
    add_recipe(site_root, slug="cibule")
    assert "slug cibule is already used" in problems(site_root)


def test_explainer_must_not_link_a_recipe(site_root):
    # Recipes that use an explainer are listed under "Použito v receptech"; the body names dishes as plain text.
    write(site_root, "content/metody/duseni.md", "Jako [[stock|vývar]].\n")
    assert "duseni: links to recipe [[stock]]" in problems(site_root)


def test_explainer_file_must_be_in_its_catalog(site_root):
    write(site_root, "content/metody/stray.md", "Text.\n")
    assert "content/metody/stray.md: not in catalog/metody.yaml" in problems(site_root)


def test_written_explainer_needs_a_banner(site_root):
    (site_root / "banners" / "duseni.svg").unlink()
    assert "duseni: written explainer has no banner" in problems(site_root)


# ---------------------------------------------------------------- derived data


def test_allergens_and_diet_pass_through_a_basic(site_root):
    add_recipe(site_root)
    site = build.load_site(site_root)
    stock, soup = site.pages["stock"], site.pages["polevka"]
    assert stock.is_basic and stock.allergens == ["celery"] and stock.diet == []
    assert soup.allergens == ["celery"] and soup.diet == []
    assert site.pages["stock"].backlinks == ["polevka"]  # used as an ingredient
    assert site.pages["cibule"].backlinks == ["polevka"]


def test_diet_is_vegetarian_with_dairy_and_vegan_without(site_root):
    add_recipe(site_root, slug="maslova", items="      - { qty: 50, unit: g, item: maslo }")
    add_recipe(site_root, slug="cibulova", items="      - { qty: 50, unit: g, item: cibule }")
    site = build.load_site(site_root)
    assert site.pages["maslova"].diet == ["vegetarian"]
    assert site.pages["maslova"].allergens == ["milk"]
    assert site.pages["cibulova"].diet == ["vegetarian", "vegan"]


def test_a_basic_override_passes_on_to_its_users(site_root):
    text = (site_root / "content/recepty/stock.md").read_text(encoding="utf-8")
    write(site_root, "content/recepty/stock.md", text.replace("status: draft", "status: draft\nallergens: []"))
    add_recipe(site_root)
    assert build.load_site(site_root).pages["polevka"].allergens == []


def test_basics_in_a_loop_fail(site_root):
    add_recipe(site_root, slug="a", groups="zaklady", items="      - { qty: 1, unit: g, item: b }")
    add_recipe(site_root, slug="b", groups="zaklady", items="      - { qty: 1, unit: g, item: a }")
    assert "basics use each other in a loop" in problems(site_root)


# ---------------------------------------------------------------- amounts


@pytest.mark.parametrize("unit, qty, factor, text", [
    ("lzice", 1, 1, "1 lžíce"),
    ("lzice", 2, 1, "2 lžíce"),
    ("lzice", 5, 1, "5 lžic"),
    ("lzice", 3, 0.5, "1,5 lžíce"),
    ("strouzek", 3, 1.5, "5 stroužků"),  # half rounds up, as in the browser scaler
    ("strouzek", 1, 1, "1 stroužek"),
    ("g", 1000, 0.75, "750 g"),
    ("g", 33, 0.5, "17 g"),
    ("ml", 500, 0.25, "130 ml"),  # from 100 ml the step is 10 ml
    ("spetka", 1, 3, "1 špetka"),  # a pinch never scales
])
def test_amounts_scale_round_and_use_czech_forms(site_root, unit, qty, factor, text):
    units = build.load_site(site_root).units
    assert build.fmt_amount(units[unit], qty, factor) == text


def test_never_rounds_below_one_step(site_root):
    units = build.load_site(site_root).units
    assert build.fmt_amount(units["lzicka"], 1, 0.1) == "0,5 lžičky"


# ---------------------------------------------------------------- rendering


def test_body_rendering_adds_design_hooks(site_root):
    add_recipe(site_root)
    site = build.load_site(site_root)
    html = build.render_body(site, site.pages["polevka"], "../")
    assert '<h2 class="c-tomato">Postup</h2>\n<ol class="steps">' in html
    assert '<a class="site-link is-draft" data-slug="stock" href="../recepty/stock.html">vývar</a>' in html
    assert '<a class="site-link is-written" data-slug="duseni" href="../metody/duseni.html">dušení</a>' in html
    assert '<p class="handnote">Poznámka.</p>' in html


def test_each_recipe_heading_keeps_its_own_colour(site_root):
    add_recipe(site_root)
    path = site_root / "content" / "recepty" / "polevka.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\n## Skladování a ohřev\n\nText.\n\n## Bezpečnost\n\nText.\n",
                    encoding="utf-8")
    site = build.load_site(site_root)
    html = build.render_body(site, site.pages["polevka"], "../")
    assert '<h2 class="c-cobalt">Skladování a ohřev</h2>' in html
    assert '<h2 class="c-tomato">Bezpečnost</h2>' in html


def test_steps_style_allows_an_intro_paragraph_before_the_list(site_root):
    add_recipe(site_root)
    path = site_root / "content/recepty/polevka.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("## Postup\n\n", "## Postup\n\nVývar uvař předem.\n\n"), encoding="utf-8")
    site = build.load_site(site_root)
    html = build.render_body(site, site.pages["polevka"], "../")
    assert '<p>Vývar uvař předem.</p>\n<ol class="steps">' in html


def test_recipe_jsonld_lists_steps_and_ingredients(site_root):
    add_recipe(site_root)
    site = build.load_site(site_root)
    data = json.loads(build.recipe_jsonld(site, site.pages["polevka"]))
    assert data["@type"] == "Recipe"
    assert [s["text"] for s in data["recipeInstructions"]] == ["Uvař vývar a duseni.", "Osol."]
    assert data["recipeIngredient"] == ["2 lžíce cibule", "500 ml polévka"]
    assert data["totalTime"] == "PT40M"


# ---------------------------------------------------------------- step tracks

# (track name, [(label, needs, Markdown text)]): Příprava 1-2, Vaření 3-5
TRACKS = [
    ("Příprava", [("cibule", [], "Nakrájej cibuli."), ("maso", [], "Nakrájej maso.")]),
    ("Vaření", [("", ["cibule"], "Osmahni cibuli."), ("", ["maso"], "Přidej maso a [[duseni]]."),
                ("", [], "Osol.")]),
]


def tracks_postup(tracks) -> str:
    """A Postup section written in the track syntax."""
    lines = []
    for name, steps in tracks:
        lines += ["", f"### {name}", ""]
        for label, needs, text in steps:
            marks = (f"{{{label}}} " if label else "") + (f"{{po {', '.join(needs)}}} " if needs else "")
            lines.append(f"1. {marks}{text}")
    return "## Postup\n" + "\n".join(lines) + "\n"


def write_postup(root, postup):
    add_recipe(root)
    path = root / "content/recepty/polevka.md"
    text = path.read_text(encoding="utf-8")
    start, end = text.index("## Postup"), text.index("## Poznámky")
    path.write_text(text[:start] + postup + "\n" + text[end:], encoding="utf-8")


def add_track_recipe(root, tracks=TRACKS):
    write_postup(root, tracks_postup(tracks))


def raw(tracks):
    return [build.RawTrack(name, [build.RawStep(text, label, needs) for label, needs, text in steps])
            for name, steps in tracks]


def parse(postup):
    found: list[str] = []
    return build.parse_tracks(postup, "r", found), found


def test_track_syntax_gives_tracks_labels_and_needs():
    (tracks, _), found = parse(tracks_postup(TRACKS))
    assert found == []
    assert tracks == raw(TRACKS)


def test_marks_come_in_any_order_and_list_numbers_are_free():
    (tracks, _), found = parse("## Postup\n\n### A\n\n3. {po x , y} {omacka}  Vař\n   dál.\n7. Osol.\n")
    assert found == []
    assert tracks == [build.RawTrack("A", [build.RawStep("Vař dál.", "omacka", ["x", "y"]),
                                           build.RawStep("Osol.", "", [])])]


def test_postup_without_tracks_stays_a_plain_list():
    assert parse("## Postup\n\n1. Vař.\n2. Osol.\n") == (None, [])


@pytest.mark.parametrize("postup, message", [
    ("1. {po a} Vař.\n", "Postup has no ### tracks, so its steps cannot have {…} marks"),
    ("Úvod.\n\n### A\n\n1. Vař.\n", "Postup has text before the first ### track"),
    ("### A\n\n1. Vař.\n\nPoznámka.\n", "track A may hold only one numbered list, not 'Poznámka.'"),
    ("### A\n\n- Vař.\n", "track A may hold only one numbered list, not '- Vař.'"),
    ("### A\n\n1. Vař {x} dál.\n", "step 1: a {…} mark must stand at the start of the step"),
    ("### A\n\n1. {Cibule} Vař.\n", "step 1: {Cibule} is neither a label"),
    ("### A\n\n1. {9a} Vař.\n", "step 1: {9a} is neither a label"),
    ("### A\n\n1. {po} Vař.\n", "step 1: {po} is neither a label"),
    ("### A\n\n1. {po a, Ba} Vař.\n", "step 1: {po …} names 'Ba', which is not a label"),
    ("### A\n\n1. {a} {b} Vař.\n", "step 1 has two labels, a and b"),
    ("### A\n\n1. {po a} {po b} Vař.\n", "step 1 has two {po …} marks"),
])
def test_bad_track_syntax_fails(postup, message):
    _, found = parse("## Postup\n\n" + postup)
    assert any(message in p for p in found), found


def test_steps_are_numbered_track_after_track():
    tracks = build.make_tracks(raw(TRACKS), "r", [])
    assert [(t.name, [s.n for s in t.steps]) for t in tracks] == [("Příprava", [1, 2]), ("Vaření", [3, 4, 5])]
    assert [t.slug for t in tracks] == ["priprava", "vareni"]
    assert [t.color for t in tracks] == ["mint", "cobalt"]
    assert [t.range for t in tracks] == ["1–2", "3–5"]
    assert [[n.n for n in s.needs] for s in tracks[1].steps] == [[1], [2], []]


def test_one_track_is_allowed():
    found: list[str] = []
    tracks = build.make_tracks(raw([("Vaření", [("", [], "Vař.")])]), "r", found)
    assert found == [] and [t.range for t in tracks] == ["1"]


def test_track_colours_are_mint_cobalt_tomato_then_mustard():
    five = [(f"Dráha {i}", [("", [], "Krok.")]) for i in range(5)]
    assert [t.color for t in build.make_tracks(raw(five), "r", [])] == ["mint", "cobalt", "tomato", "mustard", "mint"]


def test_a_step_may_need_a_later_step_and_a_step_its_track_already_waits_for():
    # Omáčka 1-3 waits for Maso 4 at step 2; step 3 names Maso 4 again, which is allowed.
    tracks = [("Omáčka", [("", [], "A."), ("", ["maso"], "B."), ("", ["maso"], "C.")]),
              ("Maso", [("maso", [], "D.")])]
    found: list[str] = []
    made = build.make_tracks(raw(tracks), "r", found)
    assert found == []
    assert [[n.n for n in s.needs] for s in made[0].steps] == [[], [4], [4]]


@pytest.mark.parametrize("first, second, message", [
    ([], ["ghost"], "step 2 needs unknown label ghost"),
    ([], ["salt"], "step 2 needs step 3 of its own track Vaření"),
    (["later"], ["first"], "steps 1 → 2 → 1 wait for each other in a circle"),
])
def test_bad_step_links_fail(first, second, message):
    # Příprava: step 1 (label "first"); Vaření: steps 2 (label "later") and 3 (label "salt")
    tracks = [("Příprava", [("first", first, "A.")]),
              ("Vaření", [("later", second, "B."), ("salt", ["first"], "C.")])]
    found: list[str] = []
    build.make_tracks(raw(tracks), "r", found)
    assert any(message in p for p in found), found


def test_two_links_into_one_track_fail():
    tracks = [("Příprava", [("a", [], "A."), ("b", [], "B.")]), ("Vaření", [("", ["b", "a"], "C.")])]
    found: list[str] = []
    made = build.make_tracks(raw(tracks), "r", found)
    assert found == ["r: step 3 needs steps 1 and 2 of track Příprava; write only the latest (2)"]
    assert [n.n for n in made[1].steps[0].needs] == [2]


def test_duplicate_labels_and_tracks_empty_tracks_and_unused_labels_fail():
    found: list[str] = []
    build.make_tracks(raw([("A", [("x", [], "1."), ("x", [], "2."), ("y", [], "3.")]), ("B", []),
                           ("Ä", [("", ["x"], "4.")]), ("A", [("", [], "5.")])]), "r", found)
    assert "r: two steps have the label x (steps 1 and 2)" in found
    assert "r: track B has no steps" in found
    assert "r: tracks A and Ä get the same id a" in found
    assert "r: two tracks are named A" in found
    assert "r: no step needs label y of step 3; remove the label" in found


def test_bad_step_links_fail_the_build(site_root):
    add_track_recipe(site_root, [("A", [("", ["ghost"], "Krok.")])])
    assert "content/recepty/polevka.md: step 1 needs unknown label ghost" in problems(site_root)


def test_marks_in_a_plain_postup_fail_the_build(site_root):
    write_postup(site_root, "## Postup\n\n1. {po a} Krok.\n")
    assert "Postup has no ### tracks" in problems(site_root)


def test_recipe_without_tracks_renders_as_before(site_root):
    add_recipe(site_root)
    site = build.load_site(site_root)
    assert site.pages["polevka"].tracks == []
    html = build.render_body(site, site.pages["polevka"], "../")
    assert 'class="tracks"' not in html and '<ol class="steps">' in html


def test_tracks_render_as_foldable_sections(site_root):
    add_track_recipe(site_root)
    site = build.load_site(site_root)
    html = build.render_body(site, site.pages["polevka"], "../")
    assert '<h2 class="c-tomato">Postup</h2>\n<div class="tracks">' in html
    assert 'class="steps"' not in html
    assert html.count('<section class="track ') == 2
    assert '<section class="track c-cobalt" aria-labelledby="draha-vareni-h">' in html
    assert ('<button type="button" class="track__head" id="draha-vareni-h" aria-expanded="true" '
            'aria-controls="draha-vareni">') in html
    assert '<span class="track__meta">kroky 3–5</span>' in html
    assert '<ol class="track__steps" id="draha-vareni" start="3">' in html
    assert re.search(r'<li class="step" id="krok-5"><button type="button" class="step__disc" '
                     r'aria-pressed="false" aria-label="Krok 5 hotový"><svg class="step__tick"[^>]*>.*?</svg>'
                     r'<span class="step__num">5</span></button>', html)
    # the following sections still get their hooks
    assert '<p class="handnote">Poznámka.</p>' in html


def test_a_step_needs_label_links_the_needed_steps(site_root):
    add_track_recipe(site_root)
    site = build.load_site(site_root)
    html = build.render_body(site, site.pages["polevka"], "../")
    step4 = re.search(r'<li class="step" id="krok-4">.*?</li>', html).group(0)
    assert ('<span class="step__needs"><span class="step__needs-w">potřebuje</span>'
            '<a class="step__need c-mint" href="#krok-2" title="Nejdřív krok 2 (Příprava)" '
            'aria-label="Nejdřív krok 2 (Příprava)">2</a></span>Přidej maso a '
            '<a class="site-link is-written" data-slug="duseni" href="../metody/duseni.html">dušení</a>.') in step4
    assert "step__needs" not in re.search(r'<li class="step" id="krok-5">.*?</li>', html).group(0)


def test_step_links_count_as_page_links_and_jsonld_has_a_section_per_track(site_root):
    add_track_recipe(site_root)
    site = build.load_site(site_root)
    page = site.pages["polevka"]
    assert page.links == ["duseni"]
    data = json.loads(build.recipe_jsonld(site, page))
    assert [(s["@type"], s["name"], [i["text"] for i in s["itemListElement"]])
            for s in data["recipeInstructions"]] == [
        ("HowToSection", "Příprava", ["Nakrájej cibuli.", "Nakrájej maso."]),
        ("HowToSection", "Vaření", ["Osmahni cibuli.", "Přidej maso a duseni.", "Osol."])]


def test_track_page_has_fold_and_done_behaviour_and_prints_open(site_root, tmp_path):
    add_track_recipe(site_root)
    out = render(site_root, tmp_path)
    assert 'id="krok-1"' in (out / "recepty" / "polevka.html").read_text(encoding="utf-8")
    js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "site.css").read_text(encoding="utf-8")
    assert "$('.track__steps', track).hidden = !open" in js
    assert "disc.setAttribute('aria-pressed'" in js and "a.classList.toggle('is-done', done)" in js
    assert ".step__disc[aria-pressed=\"true\"], .step__need.is-done { background: var(--card); color: var(--cl);" in css
    print_css = css[css.index("@media print"):]
    assert ".track__steps[hidden] { display: block !important; }" in print_css
    assert ".track__chev, .step__tick { display: none !important; }" in print_css


def test_tested_recipe_gets_resized_photos(site_root, tmp_path):
    add_recipe(site_root, status="tested")
    Image.new("RGB", (2000, 1333), "red").save(site_root / "photos.webp")
    (site_root / "photos").mkdir()
    shutil.move(site_root / "photos.webp", site_root / "photos" / "polevka.webp")
    site = build.load_site(site_root)
    out = tmp_path / "out"
    build.render_site(site, out, ROOT / "templates", ROOT / "static", tmp_path / "cache")
    for w in build.PHOTO_WIDTHS:
        with Image.open(out / "photos" / f"polevka-{w}.webp") as img:
            assert img.width == w
    html = (out / "recepty" / "polevka.html").read_text(encoding="utf-8")
    assert 'srcset="../photos/polevka-400.webp 400w' in html
    assert '"image"' in html


def test_import_photo_shrinks_and_drops_metadata(tmp_path):
    source = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # camera make, stands in for GPS and other metadata
    Image.new("RGB", (4000, 3000), "blue").save(source, exif=exif)
    target = import_photo.import_photo(source, "polevka", tmp_path / "photos")
    with Image.open(target) as img:
        assert max(img.size) == import_photo.LONG_SIDE
        assert not img.getexif()


# ---------------------------------------------------------------- the real site


@pytest.fixture(scope="module")
def real_site(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    site = build.load_site(ROOT)
    build.render_site(site, out, ROOT / "templates", ROOT / "static", tmp_path_factory.mktemp("cache"))
    return site, out


def test_real_site_builds(real_site):
    site, out = real_site
    assert (out / "index.html").exists()
    assert (out / "zaklady" / "index.html").exists()
    for page in site.pages.values():
        assert (out / page.url).exists()


def test_every_internal_link_and_asset_resolves(real_site):
    _, out = real_site
    missing = []
    for html in out.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        for ref in re.findall(r'(?:href|src)="([^"#?]+)', text):
            if ref.startswith(("http:", "https:", "mailto:")):
                continue
            if not (html.parent / ref).resolve().exists():
                missing.append(f"{html.relative_to(out)} -> {ref}")
    assert not missing, missing


def test_index_holds_previews_and_filters(real_site):
    _, out = real_site
    text = (out / "static" / "index.js").read_text(encoding="utf-8")
    data = json.loads(text.removeprefix("window.SITE_INDEX = ").rstrip().rstrip(";"))
    kure = next(p for p in data["pages"] if p["slug"] == "kure-se-spenatem-a-testovinami")
    assert kure["status"] == "draft" and "milk" in kure["allergens"]
    duseni = next(p for p in data["pages"] if p["slug"] == "duseni")
    assert data["banners"][duseni["banner"]].startswith("<svg")
    assert data["units"]["lzice"]["forms"] == ["lžíce", "lžíce", "lžic", "lžíce"]


def test_filtered_out_cards_are_not_shown():
    # .card sets display: flex, which beats the hidden attribute unless a rule restores it.
    assert ".card[hidden] { display: none; }" in (ROOT / "static" / "site.css").read_text(encoding="utf-8")


def test_current_month_frame_closes_on_the_last_shown_row():
    # The filter hides rows, so :last-child is not the last row on screen; site.js marks it instead.
    css = (ROOT / "static" / "site.css").read_text(encoding="utf-8")
    js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
    assert ".season tr.is-last td.now::before" in css
    assert "classList.toggle('is-last'" in js


def test_current_month_frame_stays_in_the_cell_gap():
    # The other months are dimmed; a frame wider than the 3px border-spacing reaches into a
    # neighbour cell, and the dimmed neighbour paints over the ink edge.
    css = (ROOT / "static" / "site.css").read_text(encoding="utf-8")
    assert "border-spacing: 3px" in css
    for rule in re.findall(r"\.season (?:thead th|td)\.now::before \{[^}]*\}", css):
        assert "left: -2.5px; right: -2.5px;" in rule, rule
    assert ".season td:not(.now) { opacity: .65; }" in css


def test_ingredient_section_has_category_and_season_filters(real_site):
    site, out = real_site
    text = (out / "static" / "index.js").read_text(encoding="utf-8")
    data = json.loads(text.removeprefix("window.SITE_INDEX = ").rstrip().rstrip(";"))
    by_slug = {p["slug"]: p for p in data["pages"]}
    assert by_slug["dyne"]["category"] == "vegetables" and by_slug["dyne"]["season"] == [9, 10, 11]
    assert by_slug["sul"]["season"] == "all-year"
    assert "season" not in by_slug["duseni"]

    html = (out / "suroviny" / "index.html").read_text(encoding="utf-8")
    assert 'class="filters"' in html and 'class="grid4 filter-list"' in html
    assert 'name="category"' in html and 'name="month"' in html
    assert '<option value="vegetables">zelenina</option>' in html
    assert '<option value="moist-heat">' not in html  # only categories this section uses
    assert '<option value="all-year">celý rok</option>' in html
    assert '<option value="11">listopad</option>' in html
    assert site.categories(next(s for s in site.sections if s.slug == "suroviny"))[0] == "vegetables"
    assert 'class="filters"' not in (out / "metody" / "index.html").read_text(encoding="utf-8")


def test_filter_boxes_share_the_fold_wrapper(real_site):
    # The fold in site.js runs only when details.filters-wrap sits in .filters-box, which
    # also holds the bottom margin.
    _, out = real_site
    for rel in ("recepty/index.html", "suroviny/index.html"):
        html = (out / rel).read_text(encoding="utf-8")
        assert re.search(r'<div class="filters-box">\s*<details class="filters-wrap"', html), rel


def test_converter_and_calendar_have_own_pages(real_site):
    _, out = real_site
    converter = (out / "prevodnik" / "index.html").read_text(encoding="utf-8")
    calendar = (out / "sezonni-kalendar" / "index.html").read_text(encoding="utf-8")
    assert 'class="converter__result"' in converter and "table class=\"season\"" not in converter
    assert 'table class="season"' in calendar and "converter__result" not in calendar
    assert not (out / "reference").exists()


def test_home_has_no_meta_description(real_site):
    _, out = real_site
    assert 'name="description"' not in (out / "index.html").read_text(encoding="utf-8")


def test_home_marks_no_tab_as_current(real_site):
    _, out = real_site
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'aria-current="page"' not in home and " on\"" not in home
    assert 'aria-current="page"' in (out / "recepty" / "index.html").read_text(encoding="utf-8")


def test_status_shows_only_on_planned_pages_without_written_counts(site_root, tmp_path):
    site = build.load_site(site_root)
    out = tmp_path / "out"
    build.render_site(site, out, ROOT / "templates", ROOT / "static", tmp_path / "cache")
    read = lambda rel: (out / rel).read_text(encoding="utf-8")
    for rel in ["index.html", *(f"{s.slug}/index.html" for s in site.sections)]:
        assert not re.search(r"[Nn]apsáno \d+ z \d+", read(rel)), rel
    assert 'class="state"' not in read(site.pages["duseni"].url)
    assert '<span class="state"><i></i>zatím nenapsáno</span>' in read(site.pages["hnednuti-masa"].url)
    js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
    assert "'napsáno'" not in js and "testováno" not in js
    assert "p.status === 'planned'" in js


def test_ingredient_categories_show_as_pills(real_site):
    site, out = real_site
    cesnek = (out / "suroviny" / "cesnek.html").read_text(encoding="utf-8")
    # On the ingredient page the pill links to the section list, filtered to the category.
    assert re.search(r'<a class="pill c-mint" href="index.html\?category=vegetables"[^>]*>'
                     r'<i class="pill__icon"><svg[^>]*>.*?</svg></i>zelenina</a>', cesnek)

    # Ingredient cards show the category instead of the section label, which repeats on every card.
    section = (out / "suroviny" / "index.html").read_text(encoding="utf-8")
    assert '<span class="lbl">suroviny</span>' not in section
    pills = re.findall(r'<span class="pill pill--small c-(\w+)">(.*?)</span>', section)
    assert len(pills) == len(next(s for s in site.sections if s.slug == "suroviny").pages)
    # Every category has its own icon and one of the four enamel colours.
    assert all(colour in build.COLORS and "<svg" in inner for colour, inner in pills)
    assert {"maso", "koření"} <= {re.sub(r"<.*>", "", inner) for _, inner in pills}


CAT_ICON = r'<i class="cat-icon c-(\w+)" title="([^"]+)" aria-hidden="true"><svg[^>]*>.+?</svg></i>'


def test_calendar_rows_show_the_category_as_an_icon(real_site):
    # A pill under the name was louder than the name; the row shows only the category disc.
    _, out = real_site
    calendar = (out / "sezonni-kalendar" / "index.html").read_text(encoding="utf-8")
    assert 'class="pill' not in calendar.split("<tbody>")[1]
    rows = re.findall(r'<th scope="row">(.*?)</th>', calendar)
    assert rows
    for row in rows:
        m = re.match(r'<span class="cat-name">' + CAT_ICON + r'<span class="sr">([^<]+): </span><a class="site-link', row)
        assert m, row
        assert m[1] in build.COLORS and m[2] == m[3]
    assert any('title="zelenina"' in row and "c-mint" in row for row in rows)


def test_recipe_ingredients_show_the_category_icon(real_site):
    _, out = real_site
    kure = (out / "recepty" / "kure-se-spenatem-a-testovinami.html").read_text(encoding="utf-8")
    items = dict((slug, li) for li, slug in re.findall(r'(<li class="ing">.*?data-slug="([\w-]+)".*?</li>)', kure))
    assert re.search(CAT_ICON.replace(r"c-(\w+)", "c-tomato").replace('title="([^"]+)"', 'title="maso"')
                     + r'<a class="site-link[^"]*" data-slug="kureci-prsa"', items["kureci-prsa"])
    assert 'class="cat-icon c-cobalt" title="koření"' in items["pepr"]


def test_a_basic_ingredient_has_no_category_icon(site_root, tmp_path):
    # A basic is a recipe and has no category.
    add_recipe(site_root)
    out = render(site_root, tmp_path)
    soup = (out / "recepty" / "polevka.html").read_text(encoding="utf-8")
    items = dict((slug, li) for li, slug in re.findall(r'(<li class="ing">.*?data-slug="([\w-]+)".*?</li>)', soup))
    assert "cat-icon" in items["cibule"]
    assert "cat-icon" not in items["stock"]


def test_search_shows_the_ingredient_category(real_site):
    _, out = real_site
    text = (out / "static" / "index.js").read_text(encoding="utf-8")
    data = json.loads(text.removeprefix("window.SITE_INDEX = ").rstrip().rstrip(";"))
    veg = data["categories"]["vegetables"]
    assert veg["label"] == "zelenina" and veg["colour"] == "mint" and "<path" in veg["icon"]
    assert set(data["categories"]) >= {p["category"] for p in data["pages"] if p.get("section") == "suroviny"}
    js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
    assert "INDEX.categories[p.category]" in js and "'cat-icon c-'" in js


def test_recipe_seasons_show_as_pills(site_root, tmp_path):
    # A recipe's seasons link to the recipe list filtered to that season, in the season's colour.
    add_recipe(site_root)
    source = site_root / "content" / "recepty" / "polevka.md"
    source.write_text(source.read_text(encoding="utf-8").replace("cuisine: czech", "cuisine: czech\nseason: [autumn, winter]"),
                      encoding="utf-8")
    out = render(site_root, tmp_path)
    soup = (out / "recepty" / "polevka.html").read_text(encoding="utf-8")
    assert re.search(r'<a class="pill c-cobalt" href="index.html\?season=winter"[^>]*>.*?zima</a>', soup)
    assert re.search(r'<a class="pill c-tomato" href="index.html\?season=autumn"[^>]*>'
                     r'<i class="pill__icon"><svg[^>]*>.*?</svg></i>podzim</a>', soup)


def test_seasons_show_as_pills(real_site):
    _, out = real_site
    # An all-year ingredient links to the all-year filter of the ingredient list.
    klizka = (out / "suroviny" / "hovezi-klizka.html").read_text(encoding="utf-8")
    assert re.search(r'<a class="pill c-year" href="index.html\?month=all-year"[^>]*>'
                     r'<i class="pill__icon"><svg[^>]*>.*?</svg></i>celý rok</a>', klizka)


@pytest.mark.parametrize("months, text", [
    ([9, 10, 11], "září – listopad"),
    ([10, 11, 12, 1], "říjen – leden"),
    ([7, 8, 9, 10, 11, 12, 1, 2, 3, 4], "červenec – duben"),
    ([3, 4, 9], "březen – duben, září"),
    ([5], "květen"),
])
def test_season_range_reads_round_the_new_year(months, text):
    assert build.season_range(months) == text


def test_season_wheel_has_leden_at_the_bottom_and_paints_in_season_last():
    wheel = build.season_wheel([12, 1])
    segs = wheel["segments"]
    assert len(segs) == 12 and wheel["count"] == 2 and wheel["range"] == "prosinec – leden"
    # Empty segments come first, so an in-season segment's ink edge is drawn after its neighbours.
    assert [s["in_season"] for s in segs] == [False] * 10 + [True] * 2
    leden = next(s for s in segs if s["month"] == 1)
    cx, cy = wheel["centre"]
    assert abs(leden["tx"] - cx) < 0.5 and leden["ty"] > cy
    cervenec = next(s for s in segs if s["month"] == 7)
    assert abs(cervenec["tx"] - cx) < 0.5 and cervenec["ty"] < cy


def test_ingredient_season_shows_as_a_year_wheel(real_site):
    _, out = real_site
    dyne = (out / "suroviny" / "dyne.html").read_text(encoding="utf-8")
    assert 'class="strip"' not in dyne
    wheel = re.search(r'<div class="wheel">.*?</p>\s*</div>', dyne, re.S).group(0)
    assert len(re.findall(r'<g class="wheel__month[^"]*" data-month="\d+"', wheel)) == 12
    assert sorted(re.findall(r'<g class="wheel__month is-in-season" data-month="(\d+)"', wheel)) == ["10", "11", "9"]
    assert "září – listopad" in wheel and 'data-months="9 10 11"' in wheel

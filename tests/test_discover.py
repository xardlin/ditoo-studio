"""Offline unit tests for Russian search expansion in apps/ditoo-studio/discover.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

STUDIO_DIR = Path(__file__).resolve().parent.parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import discover  # noqa: E402
import discover_providers  # noqa: E402


@pytest.fixture(autouse=True)
def _mock_live_pixel_frames(monkeypatch: pytest.MonkeyPatch):
    """Keep tests/test_discover.py 100% offline with zero live GitHub calls."""
    monkeypatch.setattr(discover_providers, "load_pixel_frames", lambda _dir, refresh=False: ([], False))

SAMPLE_ICONS = [
    {"codepoint": "1f43c", "tags": ["panda", "face"], "categories": ["Animals and Nature"]},
    {"codepoint": "1f438", "tags": ["frog", "face"], "categories": ["Animals and Nature"]},
    {"codepoint": "1f41d", "tags": ["honeybee", "bee"], "categories": ["Animals and Nature"]},
    {"codepoint": "1f995", "tags": ["sauropod", "dinosaur"], "categories": ["Animals and Nature"]},
    {"codepoint": "1f984", "tags": ["unicorn", "face"], "categories": ["Animals and Nature"]},
    {"codepoint": "2615", "tags": ["hot beverage", "coffee", "cup"], "categories": ["Food and Drink"]},
    {"codepoint": "1f355", "tags": ["pizza", "slice"], "categories": ["Food and Drink"]},
    {"codepoint": "1f369", "tags": ["doughnut", "donut"], "categories": ["Food and Drink"]},
    {"codepoint": "1f370", "tags": ["shortcake", "cake"], "categories": ["Food and Drink"]},
    {"codepoint": "1f375", "tags": ["teacup", "tea"], "categories": ["Food and Drink"]},
    {"codepoint": "1f47b", "tags": ["ghost"], "categories": ["Smileys and Emotions"]},
    {"codepoint": "1f604", "tags": ["smile", "laugh"], "categories": ["Smileys and Emotions"]},
    {"codepoint": "1f327", "tags": ["rain", "cloud"], "categories": ["Travel and Places"]},
    {"codepoint": "1f308", "tags": ["rainbow"], "categories": ["Travel and Places"]},
    {"codepoint": "1f525", "tags": ["fire", "flame"], "categories": ["Travel and Places"]},
    {"codepoint": "1f484", "tags": ["lipstick", "makeup"], "categories": ["Objects"]},
    {"codepoint": "1f380", "tags": ["ribbon", "bow"], "categories": ["Activities and Events"]},
    {"codepoint": "1f48d", "tags": ["ring", "diamond"], "categories": ["Objects"]},
    {"codepoint": "1f451", "tags": ["crown"], "categories": ["Objects"]},
    {"codepoint": "1f47c", "tags": ["baby angel", "halo"], "categories": ["People"]},
    {"codepoint": "1f480", "tags": ["skull"], "categories": ["Smileys and Emotions"]},
    {"codepoint": "1f381", "tags": ["wrapped gift", "present"], "categories": ["Activities and Events"]},
    {"codepoint": "1f3ae", "tags": ["video game", "controller"], "categories": ["Activities and Events"]},
    {"codepoint": "1f431", "tags": ["cat", "kitty"], "categories": ["Animals and Nature"]},
    {"codepoint": "1f497", "tags": ["pink", "heart"], "categories": ["Smileys and Emotions"]},
    {"codepoint": "1f339", "tags": ["rose"], "categories": ["Animals and Nature"]},
]


@pytest.fixture()
def catalog_dir(tmp_path: Path) -> Path:
    cache = tmp_path / "noto_catalog.json"
    cache.write_text(json.dumps({"icons": SAMPLE_ICONS}), encoding="utf-8")
    return tmp_path


def _ids(data_dir: Path, q: str) -> set[str]:
    res = discover.search_catalog(data_dir, q=q, limit=48)
    assert res["offline"] is False
    return {item["id"] for item in res["items"]}


def _noto_ids(data_dir: Path, q: str) -> set[str]:
    res = discover.search_catalog(data_dir, q=q, limit=48)
    assert res["offline"] is False
    return {item["id"] for item in res["items"] if item["source"] == "noto"}


def test_animal_and_food_queries_are_isolated(catalog_dir: Path):
    panda = _noto_ids(catalog_dir, "панда")
    assert "noto:1f43c" in panda
    assert panda.isdisjoint({"noto:1f438", "noto:1f41d", "noto:1f995"})

    coffee = _noto_ids(catalog_dir, "кофе")
    assert "noto:2615" in coffee
    assert coffee.isdisjoint({"noto:1f355", "noto:1f369", "noto:1f370"})

    # No false prefix collision between "единорог" and broad food stem "ед".
    unicorn = _noto_ids(catalog_dir, "единорог")
    assert unicorn == {"noto:1f984"}

    broad_food = _noto_ids(catalog_dir, "еда")
    assert {"noto:2615", "noto:1f355", "noto:1f369", "noto:1f370", "noto:1f375"} <= broad_food
    assert "noto:1f984" not in broad_food


def test_sailor_bratz_ghost_and_rain_queries(catalog_dir: Path):
    sailor = _ids(catalog_dir, "сейлор")
    assert "pixel:moon" in sailor
    assert "pixel:guardiansailors" in sailor

    bratz = _noto_ids(catalog_dir, "братц")
    assert {"noto:1f484", "noto:1f451", "noto:1f380", "noto:1f48d"} <= bratz

    ghost = _noto_ids(catalog_dir, "призрак")
    assert ghost == {"noto:1f47b"}

    rain = _noto_ids(catalog_dir, "дождь")
    assert "noto:1f327" in rain
    assert rain.isdisjoint({"noto:1f308", "noto:1f525"})


def test_style_and_new_russian_queries(catalog_dir: Path):
    assert _noto_ids(catalog_dir, "помада") == {"noto:1f484"}
    assert _noto_ids(catalog_dir, "бант") == {"noto:1f380"}
    assert _noto_ids(catalog_dir, "кольцо") == {"noto:1f48d"}
    assert _noto_ids(catalog_dir, "ангел") == {"noto:1f47c"}
    assert _noto_ids(catalog_dir, "череп") == {"noto:1f480"}
    assert _noto_ids(catalog_dir, "подарок") == {"noto:1f381"}
    assert _noto_ids(catalog_dir, "игры") == {"noto:1f3ae"}
    assert _noto_ids(catalog_dir, "чай") == {"noto:1f375"}
    assert _noto_ids(catalog_dir, "торт") == {"noto:1f370"}
    assert _noto_ids(catalog_dir, "пончик") == {"noto:1f369"}
    assert _noto_ids(catalog_dir, "мороженое") == set()

    for phrase in ("хеллоу китти", "хэллоу китти"):
        kitty = _noto_ids(catalog_dir, phrase)
        assert {"noto:1f431", "noto:1f380", "noto:1f497"} <= kitty
        assert "noto:1f355" not in kitty


def test_animals_category_excludes_plants_and_weather(tmp_path: Path):
    icons = [
        {"codepoint": "1f43c", "tags": ["panda"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f438", "tags": ["frog"], "categories": ["Animals and Nature"]},
        {"codepoint": "1fab7", "tags": ["lotus"], "categories": ["Animals and Nature"]},
        {"codepoint": "1fabb", "tags": ["hyacinth"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f33f", "tags": ["herb"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f343", "tags": ["leaves"], "categories": ["Animals and Nature"]},
        {"codepoint": "1faa8", "tags": ["rock"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f6d8", "tags": ["debris", "landslide"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f30b", "tags": ["volcano"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f3de_fe0f", "tags": ["national park"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f30a", "tags": ["ocean"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f32c_fe0f", "tags": ["wind face"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f30d", "tags": ["globe showing europe africa"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f30c", "tags": ["milky way"], "categories": ["Animals and Nature"]},
        {"codepoint": "1f4a7", "tags": ["droplet"], "categories": ["Animals and Nature"]},
        {"codepoint": "1fae7", "tags": ["bubbles"], "categories": ["Animals and Nature"]},
    ]
    (tmp_path / "noto_catalog.json").write_text(json.dumps({"icons": icons}), encoding="utf-8")

    animals = discover.search_catalog(tmp_path, cat="animals", limit=48)
    assert [it["title"] for it in animals["items"] if it["source"] == "noto"] == ["Panda", "Frog"]

    nature = discover.search_catalog(tmp_path, cat="nature", limit=48)
    assert len([it for it in nature["items"] if it["source"] == "noto"]) == 14


def test_no_network_used_when_cache_fresh(catalog_dir: Path, monkeypatch: pytest.MonkeyPatch):
    def _boom():
        raise AssertionError("network must not be called")

    monkeypatch.setattr(discover, "_fetch_upstream_noto", _boom)
    assert "noto:1f339" in _ids(catalog_dir, "роза")


def test_curated_ranking_pagination_and_pinned_urls(catalog_dir: Path):
    # Every curated featured item uses an immutable SHA-pinned raw.githubusercontent.com URL
    assert len(discover.CURATED_FEATURED) >= 50
    for item in discover.CURATED_FEATURED:
        assert item["url"].startswith("https://raw.githubusercontent.com/")
        assert "/main/" not in item["url"] and "/master/" not in item["url"]
        assert item.get("featured") is True

    # Unfiltered cat="all": featured first -> non-smiley noto -> smiley noto -> legacy
    page_all: list[dict] = []
    offset = 0
    total = None
    while True:
        res = discover.search_catalog(catalog_dir, cat="all", offset=offset, limit=24)
        total = res["total"]
        if not res["items"]:
            break
        page_all.extend(res["items"])
        offset += len(res["items"])
    assert len(page_all) == total
    assert len({it["id"] for it in page_all}) == total

    ranks = [discover._catalog_rank(it, demote_smileys=True)[0] for it in page_all]
    assert ranks == sorted(ranks)
    assert page_all[0]["id"] == "pf:jellyfish"
    assert all(it.get("legacy") for it in page_all[-len(discover.LEGACY_PIXEL_ITEMS):])

    # New categories & RU stems
    for cat_id in ("neon", "space", "cozy", "retro"):
        r = discover.search_catalog(catalog_dir, cat=cat_id, limit=48)
        assert r["total"] >= 5
    assert "pf:jellyfish" in _ids(catalog_dir, "медуза")
    assert "pf:lofi-desk" in _ids(catalog_dir, "лоуфай")
    assert "pf:spiral-galaxy" in _ids(catalog_dir, "галактика")
    assert "lc:sauron" in _ids(catalog_dir, "саурон")


def test_box_downscale_preserves_64px_single_pixel_star():
    from PIL import Image
    import media_import

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    img.putpixel((21, 21), (255, 255, 255, 255))
    rgb = media_import._crop_bbox_to_16x16_rgb(img, (0, 0, 64, 64))
    assert any(c > 0 for c in rgb), "64x64 single-pixel star must survive BOX downscale to 16x16"


def test_pick_random_featured_excludes_fallback_and_copies():
    all_ids = [it["id"] for it in discover.CURATED_FEATURED]
    assert len(all_ids) >= 2

    # Excludes all except one -> must always return that remaining item
    keep_id = all_ids[0]
    picked = discover.pick_random_featured(set(all_ids[1:]))
    assert picked["id"] == keep_id

    # Mutating returned dict must not mutate CURATED_FEATURED
    orig_title = discover.CURATED_FEATURED[0]["title"]
    picked["title"] = "MUTATED"
    assert discover.CURATED_FEATURED[0]["title"] == orig_title

    # Excluding all IDs falls back to full CURATED_FEATURED
    fallback = discover.pick_random_featured(all_ids)
    assert fallback["id"] in set(all_ids)

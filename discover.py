"""Online animated GIF catalog (Google Noto Emoji Animation + curated pixel art)."""
from __future__ import annotations

import importlib
import json
import random
import re
import threading
import time
from pathlib import Path

import net_guard

try:
    import discover_providers
except ImportError:
    discover_providers = None  # type: ignore[assignment]

NOTO_API_URL = "https://googlefonts.github.io/noto-emoji-animation/data/api.json"
NOTO_GIF_TMPL = "https://fonts.gstatic.com/s/e/notoemoji/latest/{codepoint}/512.gif"
GITHUB_GIF_BASE = "https://raw.githubusercontent.com/vams-skn/moon-prism-pixels/main/public/assets/gifs"
PF_GIF_BASE = "https://raw.githubusercontent.com/keschyfoo/pixel-frames/09687543c7fa9e2e16f4d711dee42d39c1f5dcb5/images"
LC_GIF_BASE = "https://raw.githubusercontent.com/scarolan/led-curtain/b700dde52bcc2c9a65943cc73f4658a00fc87ccb/gifs"
TW_GIF_BASE = "https://raw.githubusercontent.com/kennethjsmith/twinkly-studio/f1b9af65c14dadda5483b6ab688a573d43b84e47/library/samples"
CACHE_TTL_SEC = 24 * 3600
CODEPOINT_RE = re.compile(r"^[0-9a-f_]+$")
_CACHE_LOCK = threading.Lock()

UI_SOURCES: list[dict[str, str]] = [
    {"id": "all", "label": "✨ Подборка"},
    {"id": "divoom", "label": "🟦 Divoom 16×16"},
    {"id": "pixel-frames", "label": "🎨 Pixel Frames"},
    {"id": "lametric", "label": "⚡ LaMetric"},
    {"id": "noto", "label": "😊 Noto"},
]
_VALID_SOURCES = {s["id"] for s in UI_SOURCES}
_VALID_SORTS = {"popular", "latest"}


def _get_providers():
    global discover_providers
    if discover_providers is not None:
        return discover_providers
    try:
        discover_providers = importlib.import_module("discover_providers")
    except ImportError:
        return None
    return discover_providers

UI_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "label": "✨ Подборка"},
    {"id": "neon", "label": "🌀 Неон и вайб"},
    {"id": "space", "label": "🌌 Космос"},
    {"id": "cozy", "label": "🕯️ Уют"},
    {"id": "retro", "label": "👾 Пиксель и игры"},
    {"id": "glam", "label": "👑 Гламур"},
    {"id": "magic", "label": "✨ Магия"},
    {"id": "love", "label": "💖 Любовь"},
    {"id": "animals", "label": "🐱 Животные"},
    {"id": "food", "label": "🍓 Еда"},
    {"id": "nature", "label": "🌸 Природа"},
    {"id": "smileys", "label": "😊 Эмоции"},
    {"id": "symbols", "label": "🎵 Символы"},
]


def _curated(
    cid: str,
    title: str,
    url: str,
    category: str,
    source: str,
    tags: list[str],
    *,
    featured: bool = True,
    legacy: bool = False,
) -> dict:
    item = {
        "id": cid,
        "title": title,
        "url": url,
        "category": category,
        "source": source,
        "tags": tags,
        "featured": featured,
    }
    if legacy:
        item["legacy"] = True
    return item


CURATED_FEATURED: list[dict] = [
    # Top 24 showcase (page 1 — visually curated 16x16 standouts)
    _curated("pf:jellyfish", "Медуза", f"{PF_GIF_BASE}/jellyfish.gif", "neon", "pixel-frames", ["jellyfish", "neon", "ocean", "sea", "медуза", "неон", "океан", "море"]),
    _curated("pf:lava-lamp", "Лава-лампа", f"{PF_GIF_BASE}/lava-lamp.gif", "cozy", "pixel-frames", ["lava", "lamp", "cozy", "retro", "лава", "лампа", "уют", "ретро"]),
    _curated("pf:aurora-green", "Северное сияние", f"{PF_GIF_BASE}/aurora-green.gif", "nature", "pixel-frames", ["aurora", "northern", "lights", "night", "сияние", "северное", "ночь", "космос"]),
    _curated("pf:spiral-galaxy", "Спиральная галактика", f"{PF_GIF_BASE}/spiral-galaxy.gif", "space", "pixel-frames", ["galaxy", "spiral", "space", "stars", "галактика", "космос", "звезды", "неон"]),
    _curated("pf:retro-grid-pink", "Синтвейв закат", f"{PF_GIF_BASE}/retro-grid-pink.gif", "neon", "pixel-frames", ["synthwave", "retrowave", "sunset", "grid", "pink", "синтвейв", "закат", "неон", "ретро", "кибер"]),
    _curated("pf:disco-ball", "Диско-шар", f"{PF_GIF_BASE}/disco-ball.gif", "glam", "pixel-frames", ["disco", "ball", "party", "sparkle", "glam", "диско", "шар", "гламур", "вечеринка"]),
    _curated("pf:deep-sea-aquarium", "Ночной аквариум", f"{PF_GIF_BASE}/deep-sea-aquarium.gif", "animals", "pixel-frames", ["aquarium", "fish", "deep", "sea", "ocean", "аквариум", "рыбки", "рыба", "море", "океан"]),
    _curated("pf:plasma-neon", "Неоновая плазма", f"{PF_GIF_BASE}/plasma-neon.gif", "neon", "pixel-frames", ["plasma", "neon", "cyber", "abstract", "плазма", "неон", "кибер", "переливы"]),
    _curated("pf:ufo", "НЛО над полем", f"{PF_GIF_BASE}/ufo.gif", "space", "pixel-frames", ["ufo", "alien", "space", "saucer", "нло", "космос", "пришелец", "тарелка"]),
    _curated("pf:lofi-desk", "Лоуфай-стол", f"{PF_GIF_BASE}/lofi-desk.gif", "cozy", "pixel-frames", ["lofi", "desk", "cozy", "night", "lamp", "лоуфай", "уют", "ночь", "лампа", "стол"]),
    _curated("pf:bubbling-potion", "Зелье магии", f"{PF_GIF_BASE}/bubbling-potion.gif", "magic", "pixel-frames", ["potion", "magic", "flask", "witch", "зелье", "магия", "колба", "волшебство"]),
    _curated("pf:rainbow-heart-glow", "Неоновое сердце", f"{PF_GIF_BASE}/rainbow-heart-glow.gif", "love", "pixel-frames", ["heart", "rainbow", "glow", "neon", "love", "сердце", "радуга", "неон", "любовь"]),
    _curated("lc:sauron", "Око Саурона", f"{LC_GIF_BASE}/sauron.gif", "magic", "pixel-led", ["sauron", "eye", "fire", "lotr", "magic", "око", "саурон", "огонь", "магия", "глаз"]),
    _curated("tw:rainbow-rain", "Радужный дождь", f"{TW_GIF_BASE}/Rainbow%20Rain.gif", "neon", "pixel-twinkly", ["rainbow", "rain", "neon", "glow", "радуга", "дождь", "неон", "поток"]),
    _curated("pf:sleeping-cat", "Спящий котик", f"{PF_GIF_BASE}/sleeping-cat.gif", "animals", "pixel-frames", ["cat", "sleep", "sleeping", "cozy", "кот", "котик", "сон", "спит", "уют"]),
    _curated("pf:aurora-purple", "Фиолетовое сияние", f"{PF_GIF_BASE}/aurora-purple.gif", "space", "pixel-frames", ["aurora", "purple", "lights", "night", "сияние", "фиолетовый", "ночь", "космос"]),
    _curated("pf:neon-blobs", "Неоновые сферы", f"{PF_GIF_BASE}/neon-blobs.gif", "neon", "pixel-frames", ["neon", "blobs", "lava", "pink", "неон", "сферы", "лава", "розовый"]),
    _curated("pf:retro-grid-cyan", "Кибер-горизонт", f"{PF_GIF_BASE}/retro-grid-cyan.gif", "neon", "pixel-frames", ["cyber", "synthwave", "cyan", "grid", "retro", "кибер", "синтвейв", "горизонт", "неон", "ретро"]),
    _curated("pf:arcade-cabinet", "Аркадный автомат", f"{PF_GIF_BASE}/arcade-cabinet.gif", "retro", "pixel-frames", ["arcade", "cabinet", "game", "retro", "pixel", "аркада", "автомат", "игра", "ретро", "пиксель"]),
    _curated("pf:dragon-boss", "Огненный дракон", f"{PF_GIF_BASE}/dragon-boss.gif", "retro", "pixel-frames", ["dragon", "boss", "fire", "retro", "game", "дракон", "босс", "огонь", "игра", "пиксель"]),
    _curated("pf:neon-tunnel", "Неоновый тоннель", f"{PF_GIF_BASE}/neon-tunnel.gif", "neon", "pixel-frames", ["neon", "tunnel", "vortex", "pink", "неон", "тоннель", "воронка", "розовый"]),
    _curated("pf:spinning-earth", "Вращение Земли", f"{PF_GIF_BASE}/spinning-earth.gif", "space", "pixel-frames", ["earth", "planet", "globe", "space", "земля", "планета", "космос"]),
    _curated("pf:power-gem", "Кристалл силы", f"{PF_GIF_BASE}/power-gem.gif", "magic", "pixel-frames", ["gem", "crystal", "diamond", "magic", "кристалл", "алмаз", "магия", "бриллиант"]),
    _curated("pf:cat-blink", "Моргающий котик", f"{PF_GIF_BASE}/cat-blink.gif", "animals", "pixel-frames", ["cat", "blink", "cute", "pixel", "кот", "котик", "киса", "милый"]),
    # Page 2 & 3 — more crisp 16x16 pixel-art animations
    _curated("pf:aquarium", "Морской аквариум", f"{PF_GIF_BASE}/aquarium.gif", "animals", "pixel-frames", ["aquarium", "fish", "sea", "ocean", "аквариум", "рыбки", "рыба", "море"]),
    _curated("pf:plasma-sunset", "Закатная плазма", f"{PF_GIF_BASE}/plasma-sunset.gif", "neon", "pixel-frames", ["plasma", "sunset", "warm", "orange", "плазма", "закат", "неон", "переливы"]),
    _curated("pf:plasma-ocean", "Океанская плазма", f"{PF_GIF_BASE}/plasma-ocean.gif", "neon", "pixel-frames", ["plasma", "ocean", "cyan", "blue", "плазма", "океан", "неон", "волны"]),
    _curated("tw:plasma", "Радужная плазма", f"{TW_GIF_BASE}/Plasma.gif", "neon", "pixel-twinkly", ["plasma", "rainbow", "neon", "fluid", "плазма", "радуга", "неон"]),
    _curated("tw:ember", "Угли и лава", f"{TW_GIF_BASE}/Ember.gif", "cozy", "pixel-twinkly", ["ember", "lava", "fire", "warm", "угли", "лава", "огонь", "уют"]),
    _curated("pf:rainbow-wave", "Радужная волна", f"{PF_GIF_BASE}/rainbow-wave.gif", "neon", "pixel-frames", ["rainbow", "wave", "color", "neon", "радуга", "волна", "неон"]),
    _curated("pf:rainbow-sparkle", "Искристая радуга", f"{PF_GIF_BASE}/rainbow-sparkle.gif", "nature", "pixel-frames", ["rainbow", "sparkle", "sky", "cute", "радуга", "искры", "небо"]),
    _curated("pf:matrix-rain-green", "Код Матрицы", f"{PF_GIF_BASE}/matrix-rain-green.gif", "neon", "pixel-frames", ["matrix", "code", "rain", "cyber", "green", "матрица", "код", "кибер", "неон"]),
    _curated("pf:fire-blue", "Синее пламя", f"{PF_GIF_BASE}/fire-blue.gif", "magic", "pixel-frames", ["fire", "blue", "flame", "magic", "огонь", "пламя", "синий", "магия"]),
    _curated("pf:fire-green", "Изумрудное пламя", f"{PF_GIF_BASE}/fire-green.gif", "magic", "pixel-frames", ["fire", "green", "flame", "magic", "огонь", "пламя", "зеленый", "магия"]),
    _curated("pf:spinning-mars", "Красный Марс", f"{PF_GIF_BASE}/spinning-mars.gif", "space", "pixel-frames", ["mars", "planet", "space", "red", "марс", "планета", "космос"]),
    _curated("pf:rocket-launch", "Запуск ракеты", f"{PF_GIF_BASE}/rocket-launch.gif", "space", "pixel-frames", ["rocket", "launch", "space", "stars", "ракета", "запуск", "космос"]),
    _curated("pf:moon-phases", "Фазы Луны", f"{PF_GIF_BASE}/moon-phases.gif", "space", "pixel-frames", ["moon", "phases", "night", "space", "луна", "фазы", "ночь", "космос"]),
    _curated("pf:comet", "Комета", f"{PF_GIF_BASE}/comet.gif", "space", "pixel-frames", ["comet", "meteor", "space", "night", "комета", "метеор", "космос", "звезды"]),
    _curated("pf:space-shooter", "Космо-шутер", f"{PF_GIF_BASE}/space-shooter.gif", "retro", "pixel-frames", ["space", "shooter", "arcade", "game", "retro", "космос", "игра", "аркада", "ретро", "пиксель"]),
    _curated("pf:retro-racer", "Ретро-гонка", f"{PF_GIF_BASE}/retro-racer.gif", "retro", "pixel-frames", ["racer", "car", "sunset", "retro", "game", "гонка", "машина", "ретро", "игра"]),
    _curated("pf:equalizer-pink", "Розовый эквалайзер", f"{PF_GIF_BASE}/equalizer-pink.gif", "symbols", "pixel-frames", ["equalizer", "music", "pink", "bars", "эквалайзер", "музыка", "неон", "розовый"]),
    _curated("pf:equalizer-rainbow", "Цветной эквалайзер", f"{PF_GIF_BASE}/equalizer-rainbow.gif", "symbols", "pixel-frames", ["equalizer", "music", "rainbow", "bars", "эквалайзер", "музыка", "радуга"]),
    _curated("pf:vinyl-record", "Виниловая пластинка", f"{PF_GIF_BASE}/vinyl-record.gif", "retro", "pixel-frames", ["vinyl", "record", "music", "retro", "винил", "пластинка", "музыка", "ретро"]),
    _curated("pf:spinning-cassette", "Аудиокассета", f"{PF_GIF_BASE}/spinning-cassette.gif", "retro", "pixel-frames", ["cassette", "tape", "music", "retro", "кассета", "музыка", "ретро"]),
    _curated("pf:boombox", "Бумбокс", f"{PF_GIF_BASE}/boombox.gif", "retro", "pixel-frames", ["boombox", "stereo", "music", "retro", "бумбокс", "музыка", "ретро"]),
    _curated("pf:neon-open-sign", "Неон OPEN", f"{PF_GIF_BASE}/neon-open-sign.gif", "neon", "pixel-frames", ["neon", "open", "sign", "cyber", "неон", "вывеска", "кибер"]),
    _curated("pf:sparkling-heart", "Искристое сердце", f"{PF_GIF_BASE}/sparkling-heart.gif", "love", "pixel-frames", ["heart", "sparkle", "pink", "love", "сердце", "розовый", "любовь", "искры"]),
    _curated("pf:cozy-fireplace", "Уютный камин", f"{PF_GIF_BASE}/cozy-fireplace.gif", "cozy", "pixel-frames", ["fireplace", "fire", "cozy", "winter", "камин", "огонь", "уют", "зима"]),
    _curated("pf:rainy-window", "Окно в дождь", f"{PF_GIF_BASE}/rainy-window.gif", "cozy", "pixel-frames", ["rain", "window", "cozy", "lofi", "дождь", "окно", "уют", "лоуфай"]),
    _curated("pf:snow-globe", "Снежный шар", f"{PF_GIF_BASE}/snow-globe.gif", "cozy", "pixel-frames", ["snow", "globe", "winter", "cozy", "снежный", "шар", "снег", "зима", "уют"]),
    _curated("pf:winter-cabin", "Зимний домик", f"{PF_GIF_BASE}/winter-cabin.gif", "cozy", "pixel-frames", ["cabin", "winter", "snow", "cozy", "домик", "зима", "снег", "уют"]),
    _curated("pf:snowy-lantern", "Зимний фонарь", f"{PF_GIF_BASE}/snowy-lantern.gif", "cozy", "pixel-frames", ["lantern", "snow", "winter", "night", "фонарь", "снег", "зима", "уют"]),
    _curated("pf:fairy-lights", "Гирлянда", f"{PF_GIF_BASE}/fairy-lights.gif", "cozy", "pixel-frames", ["lights", "fairy", "cozy", "warm", "гирлянда", "огоньки", "уют"]),
    _curated("pf:red-lanterns", "Красные фонарики", f"{PF_GIF_BASE}/red-lanterns.gif", "cozy", "pixel-frames", ["lantern", "red", "asian", "cozy", "фонарики", "фонарь", "красный", "уют"]),
    _curated("pf:treasure-chest", "Сундук сокровищ", f"{PF_GIF_BASE}/treasure-chest.gif", "retro", "pixel-frames", ["treasure", "chest", "gold", "rpg", "game", "сундук", "сокровища", "золото", "игра"]),
    _curated("pf:bouncing-slime", "Прыгающий слайм", f"{PF_GIF_BASE}/bouncing-slime.gif", "retro", "pixel-frames", ["slime", "cute", "rpg", "game", "слайм", "слизь", "игра", "пиксель"]),
    _curated("pf:brick-breaker", "Арканоид", f"{PF_GIF_BASE}/brick-breaker.gif", "retro", "pixel-frames", ["brick", "breaker", "arcade", "game", "retro", "арканоид", "аркада", "игра", "ретро"]),
    _curated("pf:snake-game", "Змейка", f"{PF_GIF_BASE}/snake-game.gif", "retro", "pixel-frames", ["snake", "retro", "game", "arcade", "змейка", "игра", "ретро"]),
    _curated("pf:croaking-frog", "Поющая лягушка", f"{PF_GIF_BASE}/croaking-frog.gif", "animals", "pixel-frames", ["frog", "cute", "pixel", "лягушка", "жаба", "милый"]),
    _curated("pf:hopping-bunny", "Прыгающий зайка", f"{PF_GIF_BASE}/hopping-bunny.gif", "animals", "pixel-frames", ["bunny", "rabbit", "cute", "зайка", "заяц", "кролик", "милый"]),
    _curated("pf:night-owl", "Ночная сова", f"{PF_GIF_BASE}/night-owl.gif", "animals", "pixel-frames", ["owl", "night", "cute", "сова", "ночь", "птица"]),
    _curated("pf:butterfly", "Бабочка", f"{PF_GIF_BASE}/butterfly.gif", "nature", "pixel-frames", ["butterfly", "pink", "spring", "бабочка", "природа", "весна"]),
    _curated("pf:spooky-ghost", "Привидение", f"{PF_GIF_BASE}/spooky-ghost.gif", "magic", "pixel-frames", ["ghost", "spooky", "night", "halloween", "привидение", "призрак", "ночь"]),
    _curated("pf:bats-full-moon", "Летучие мыши", f"{PF_GIF_BASE}/bats-full-moon.gif", "magic", "pixel-frames", ["bat", "bats", "moon", "night", "летучие", "мыши", "луна", "ночь"]),
    _curated("lc:aurora", "Полярное сияние", f"{LC_GIF_BASE}/aurora.gif", "nature", "pixel-led", ["aurora", "lights", "forest", "night", "сияние", "полярное", "северное", "лес"]),
    _curated("lc:cauldron", "Котёл с зельем", f"{LC_GIF_BASE}/cauldron.gif", "magic", "pixel-led", ["cauldron", "potion", "witch", "magic", "котел", "зелье", "магия", "ведьма"]),
    _curated("lc:mushrooms", "Лесные грибочки", f"{LC_GIF_BASE}/mushrooms.gif", "nature", "pixel-led", ["mushroom", "mushrooms", "forest", "cozy", "грибы", "грибочки", "лес", "уют"]),
    _curated("lc:owl", "Пиксельная сова", f"{LC_GIF_BASE}/owl.gif", "animals", "pixel-led", ["owl", "night", "pixel", "сова", "ночь", "пиксель"]),
    _curated("lc:fox", "Лисичка", f"{LC_GIF_BASE}/fox.gif", "animals", "pixel-led", ["fox", "cute", "pixel", "лиса", "лисичка", "пиксель"]),
    _curated("lc:snowflake", "Снежинка", f"{LC_GIF_BASE}/snowflake.gif", "nature", "pixel-led", ["snowflake", "snow", "winter", "crystal", "снежинка", "снег", "зима"]),
]

LEGACY_PIXEL_ITEMS: list[dict] = [
    _curated("pixel:moon", "Сейлор Мун", f"{GITHUB_GIF_BASE}/moon.gif", "glam", "pixel", ["sailor", "moon", "usagi", "crescent", "сейлор", "луна", "glam"], featured=False, legacy=True),
    _curated("pixel:venus", "Сейлор Венера", f"{GITHUB_GIF_BASE}/venus.gif", "glam", "pixel", ["sailor", "venus", "сейлор", "венера", "love", "glam"], featured=False, legacy=True),
    _curated("pixel:mercury", "Сейлор Меркурий", f"{GITHUB_GIF_BASE}/mercury.gif", "glam", "pixel", ["sailor", "mercury", "сейлор", "меркурий", "water", "glam"], featured=False, legacy=True),
    _curated("pixel:mars", "Сейлор Марс", f"{GITHUB_GIF_BASE}/mars.gif", "glam", "pixel", ["sailor", "mars", "сейлор", "марс", "fire", "glam"], featured=False, legacy=True),
    _curated("pixel:jupiter", "Сейлор Юпитер", f"{GITHUB_GIF_BASE}/jupiter.gif", "glam", "pixel", ["sailor", "jupiter", "сейлор", "юпитер", "thunder", "glam"], featured=False, legacy=True),
    _curated("pixel:guardiansailors", "Сейлор Воины", f"{GITHUB_GIF_BASE}/guardiansailors.gif", "glam", "pixel", ["sailor", "guardians", "moon", "сейлор", "воины", "team", "glam"], featured=False, legacy=True),
]

CURATED_ITEMS: list[dict] = CURATED_FEATURED + LEGACY_PIXEL_ITEMS

RU_STEMS: list[tuple[tuple[str, ...], str]] = [
    # Broad categories & themes
    (("еда", "еду", "еды", "еде", "едой", "вкус"), "coffee cake shortcake strawberry pizza donut doughnut ice cream boba peach cherry avocado tea teacup food"),
    (("животн", "звер"), "cat dog frog unicorn panda fox rabbit bunny penguin owl bee octopus dragon dinosaur butterfly bear"),
    (("эмоц",), "smile smiling laugh laughing cry crying ghost sunglasses cool"),
    (("братц", "гламур"), "crown gem diamond sparkle sparkles disco kiss lipstick ribbon bow"),
    (("сейлор",), "sailor moon"),
    (("лун",), "moon crescent"),
    (("серд", "люб"), "heart hearts love"),
    (("маг", "волш", "искр"), "magic wand crystal sparkle sparkles"),
    (("звезд",), "star stars"),
    (("корон",), "crown"),
    (("брил", "алмаз"), "gem diamond"),
    (("поцел", "губ"), "kiss lips"),
    # Style & missing RU queries
    (("помад",), "lipstick"),
    (("бант",), "ribbon bow"),
    (("кольц",), "ring"),
    (("аниме", "кавай", "мил"), "sparkle sparkles heart hearts cute blossom star stars cat"),
    (("хэллоу", "хеллоу", "китти"), "cat ribbon bow pink heart hearts"),
    (("ангел",), "angel halo"),
    (("черт", "демон"), "devil imp"),
    (("череп",), "skull"),
    (("подар",), "gift present"),
    (("праздн",), "party confetti"),
    (("игр", "гейм"), "game controller"),
    # Animals
    (("кот", "кош", "кис"), "cat"),
    (("соб", "щенок", "щенк", "пес"), "dog"),
    (("лягуш",), "frog"),
    (("единорог",), "unicorn"),
    (("панд",), "panda"),
    (("лис",), "fox"),
    (("зай", "крол"), "rabbit bunny"),
    (("пингв",), "penguin"),
    (("сов",), "owl"),
    (("пчел",), "bee"),
    (("осьм",), "octopus"),
    (("драк",), "dragon"),
    (("дино",), "dinosaur"),
    (("бабоч",), "butterfly"),
    (("миш", "медв"), "bear"),
    # Food & drink
    (("коф", "чашк"), "coffee cup"),
    (("торт",), "cake shortcake"),
    (("клубн",), "strawberry strawberries"),
    (("пицц",), "pizza"),
    (("понч",), "donut doughnut"),
    (("морож",), "ice cream"),
    (("боб",), "boba"),
    (("перс",), "peach"),
    (("вишн",), "cherry cherries"),
    (("авокад",), "avocado"),
    (("чай", "чая", "чаю", "чае"), "tea teacup"),
    # Nature & weather
    (("цвет", "сакур"), "flower flowers blossom"),
    (("роз",), "rose"),
    (("тюльп",), "tulip"),
    (("дожд",), "rain"),
    (("снег",), "snow snowflake snowman"),
    (("солнц",), "sun"),
    (("облак",), "cloud"),
    (("радуг",), "rainbow"),
    (("огон", "пожар"), "fire flame"),
    (("ноч", "сон"), "night sleep moon"),
    (("призрак",), "ghost"),
    # Smileys, objects & styles
    (("улыб", "смех", "смайл"), "smile smiling laugh laughing"),
    (("плач", "груст"), "cry crying sad"),
    (("крут", "очк"), "sunglasses cool"),
    (("музык", "нот"), "music note"),
    (("танц",), "dance dancing"),
    (("диск",), "disco"),
    (("науш",), "headphone headphones"),
    (("космос", "планет", "сатурн"), "space planet galaxy"),
    (("ракет",), "rocket"),
    (("нло",), "ufo"),
    # Unusual pixel-art scenes & vibes
    (("неон", "кибер", "синтвейв"), "neon cyber synthwave retrowave"),
    (("матриц",), "matrix code"),
    (("плазм",), "plasma"),
    (("лав",), "lava lamp"),
    (("сияни", "полярн"), "aurora northern"),
    (("аквариум", "рыб", "океан"), "aquarium fish ocean sea"),
    (("медуз",), "jellyfish"),
    (("галактик",), "galaxy spiral"),
    (("уют", "лоуфай"), "cozy lofi"),
    (("камин",), "fireplace"),
    (("фонар",), "lantern"),
    (("зель", "котел"), "potion cauldron"),
    (("аркад",), "arcade"),
    (("винил", "пластинк"), "vinyl record"),
    (("кассет",), "cassette tape"),
    (("змейк",), "snake"),
    (("слайм",), "slime"),
    (("эквалайзер",), "equalizer"),
    (("пиксел",), "pixel"),
    (("гриб",), "mushroom mushrooms"),
    (("саурон", "око"), "sauron eye"),
]

_GLAM_KW = ("crown", "gem", "diamond", "lipstick", "kiss", "ribbon", "bow", "purse", "disco", "ring", "tiara", "mirror", "nail", "heel")
_MAGIC_KW = ("magic", "wand", "crystal", "sparkle", "star", "comet", "crescent", "moon", "unicorn", "witch", "fairy", "rocket", "ufo", "planet", "galaxy")
_LOVE_KW = ("heart", "love", "cupid", "hug", "valentine", "romance", "affection")
_NATURE_KW = (
    "flower", "blossom", "rose", "tulip", "leaf", "leaves", "tree", "sun", "rain",
    "snow", "cloud", "rainbow", "mushroom", "cactus", "plant", "fire", "wave",
    "clover", "palm", "hibiscus", "sunflower", "maple", "seedling", "lotus",
    "hyacinth", "herb", "rock", "debris", "landslide", "volcano", "national park",
    "ocean", "wind", "cyclone", "tornado", "droplet", "globe", "milky way",
    "bubbles", "bouquet", "evergreen", "deciduous", "wheat", "grass", "bamboo",
    "coral", "moss", "mountain", "island", "lightning", "fog", "feather", "shell",
)


def _clean_tag(tag: str) -> str:
    return tag.strip().strip(":").replace("-", " ").replace("_", " ").strip().lower()


def _map_category(raw_cats: list[str], tags: list[str]) -> str:
    joined = " ".join(tags)
    if any(k in joined for k in _GLAM_KW):
        return "glam"
    if any(k in joined for k in _LOVE_KW):
        return "love"
    if any(k in joined for k in _MAGIC_KW):
        return "magic"
    cats_l = {c.lower() for c in raw_cats}
    if "food and drink" in cats_l:
        return "food"
    if "animals and nature" in cats_l:
        return "nature" if any(k in joined for k in _NATURE_KW) else "animals"
    if "smileys and emotions" in cats_l or "people" in cats_l:
        return "smileys"
    if "travel and places" in cats_l:
        return "nature"
    if "activities and events" in cats_l:
        return "glam" if any(k in joined for k in ("party", "confetti", "gift", "trophy")) else "symbols"
    return "symbols"


def _validate_noto_payload(data: object) -> list[dict] | None:
    if not isinstance(data, dict):
        return None
    icons = data.get("icons")
    if not isinstance(icons, list):
        return None
    out: list[dict] = []
    for raw in icons:
        if not isinstance(raw, dict):
            continue
        cp = raw.get("codepoint")
        tags = raw.get("tags")
        cats = raw.get("categories")
        if not isinstance(cp, str) or not isinstance(tags, list) or not isinstance(cats, list):
            continue
        cp_clean = cp.strip().lower()
        if not CODEPOINT_RE.match(cp_clean):
            continue
        clean_tags = [_clean_tag(t) for t in tags if isinstance(t, str) and _clean_tag(t)]
        clean_cats = [c for c in cats if isinstance(c, str)]
        title = (clean_tags[0] if clean_tags else cp_clean).title()
        out.append({
            "id": f"noto:{cp_clean}",
            "title": title,
            "url": NOTO_GIF_TMPL.format(codepoint=cp_clean),
            "category": _map_category(clean_cats, clean_tags),
            "source": "noto",
            "tags": clean_tags,
        })
    if icons and not out:
        return None
    return out

MAX_CATALOG_BYTES = 2 * 1024 * 1024
_NOTO_ALLOWED_HOSTS = frozenset({"googlefonts.github.io"})
_noto_mem_cache: dict[str, tuple[float, list[dict]]] = {}


def _fetch_upstream_noto() -> dict:
    data = net_guard.fetch_public_json(
        NOTO_API_URL,
        method="GET",
        allowed_hosts=_NOTO_ALLOWED_HOSTS,
        max_bytes=MAX_CATALOG_BYTES,
        read_timeout=10.0,
        user_agent="ditoo-studio/1.9",
    )
    if not isinstance(data, dict):
        raise ValueError("Unexpected Noto catalog payload")
    return data


def _read_cache(cache_path: Path) -> tuple[list[dict] | None, float]:
    if not cache_path.exists():
        return None, 0.0
    try:
        mtime = cache_path.stat().st_mtime
        ckey = str(cache_path)
        mem = _noto_mem_cache.get(ckey)
        if mem is not None and mem[0] == mtime:
            return mem[1], mtime
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        validated = _validate_noto_payload(payload)
        if validated is not None:
            _noto_mem_cache[ckey] = (mtime, validated)
        return validated, mtime
    except Exception:
        return None, 0.0


def _write_cache(cache_path: Path, payload: dict) -> None:
    net_guard.atomic_write_json(cache_path, payload, indent=None)
    _noto_mem_cache.pop(str(cache_path), None)


def _load_noto_items(data_dir: Path, refresh: bool = False) -> tuple[list[dict], bool]:
    cache_path = data_dir / "noto_catalog.json"
    with _CACHE_LOCK:
        cached, mtime = _read_cache(cache_path)
        now = time.time()
        if not refresh and cached is not None and (now - mtime) < CACHE_TTL_SEC:
            return cached, False
    try:
        payload = _fetch_upstream_noto()
        validated = _validate_noto_payload(payload)
        if validated is not None:
            with _CACHE_LOCK:
                _write_cache(cache_path, payload)
            return validated, False
    except Exception:
        pass
    with _CACHE_LOCK:
        cached_after, _ = _read_cache(cache_path)
    if cached_after is not None:
        return cached_after, True
    if cached is not None:
        return cached, True
    return [], True


def _expand_query_groups(q: str) -> list[list[str]]:
    norm = (q or "").lower().replace("ё", "е").strip()
    if not norm:
        return []
    tokens = [t for t in re.split(r"[\s,;]+", norm) if t]
    groups: list[list[str]] = []
    for tok in tokens:
        expanded: list[str] = [tok]
        for stems, en_words in RU_STEMS:
            if any(tok.startswith(s) for s in stems):
                expanded.extend(en_words.split())
        groups.append(expanded)
    return groups


_ASCII_WORD_RE = re.compile(r"^[a-z0-9]+$")


def _english_search_query(q: str) -> str:
    norm = (q or "").lower().replace("ё", "е").strip()
    if not norm:
        return ""
    tokens = [t for t in re.split(r"[\s,;]+", norm) if t]
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        cleaned = re.sub(r"[^a-zа-я0-9]", "", tok)
        if not cleaned:
            continue
        if _ASCII_WORD_RE.match(cleaned):
            if cleaned not in seen:
                seen.add(cleaned)
                out.append(cleaned)
        else:
            best_len = 0
            best_en = ""
            for stems, en_words in RU_STEMS:
                for s in stems:
                    if cleaned.startswith(s) and len(s) > best_len:
                        best_len = len(s)
                        best_en = en_words
            if best_en:
                primary = best_en.split()[0].lower()
                if _ASCII_WORD_RE.match(primary) and primary not in seen:
                    seen.add(primary)
                    out.append(primary)
        if len(out) >= 3:
            break
    return " ".join(out[:3])


def _matches_item(item: dict, cat_clean: str, groups: list[list[str]], animated_only: bool) -> bool:
    if animated_only and not item.get("animated", True):
        return False
    if cat_clean and cat_clean != "all" and item.get("category") != cat_clean:
        return False
    if not groups:
        return True
    haystack = " ".join([
        str(item.get("id", "")),
        str(item.get("title", "")),
        str(item.get("category", "")),
        " ".join(str(t) for t in (item.get("tags") or [])),
    ]).lower().replace("ё", "е")
    words = set(re.findall(r"[a-zа-я0-9]+", haystack))
    return all(
        any((kw in words) if i > 0 else (kw in haystack) for i, kw in enumerate(grp))
        for grp in groups
    )


def _catalog_rank(item: dict, *, demote_smileys: bool) -> tuple[int, int]:
    if item.get("featured"):
        return (0, 0)
    if item.get("legacy"):
        return (4, 0)
    if item.get("source") == "pixel-frames":
        return (1, 0 if item.get("animated", True) else 1)
    if item.get("source") == "noto":
        if demote_smileys and item.get("category") == "smileys":
            return (3, 0)
        return (2, 0)
    return (2, 1)


def _build_response(
    items: list[dict],
    total: int,
    offset: int,
    limit: int,
    offline: bool,
    categories: list[dict[str, str]],
    source: str,
    sort: str,
) -> dict:
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "offline": offline,
        "categories": categories,
        "sources": UI_SOURCES,
        "source": source,
        "sort": sort,
    }


def search_catalog(
    data_dir: Path,
    q: str = "",
    cat: str = "all",
    offset: int = 0,
    limit: int = 24,
    refresh: bool = False,
    source: str = "all",
    sort: str = "popular",
    animated_only: bool = False,
) -> dict:
    eff_limit = max(1, min(48, int(limit)))
    eff_offset = max(0, int(offset))
    cat_clean = (cat or "all").strip().lower()
    src_raw = (source or "all").strip().lower()
    source_clean = src_raw if src_raw in _VALID_SOURCES else "all"
    sort_raw = (sort or "popular").strip().lower()
    sort_clean = sort_raw if sort_raw in _VALID_SORTS else "popular"
    anim_flag = bool(animated_only)
    providers = _get_providers()

    if source_clean == "divoom":
        cats = getattr(providers, "DIVOOM_CATEGORIES", UI_CATEGORIES) if providers else UI_CATEGORIES
        if providers is None:
            return _build_response([], 0, eff_offset, eff_limit, True, cats, source_clean, sort_clean)
        res = providers.search_divoom(
            q_en=_english_search_query(q),
            cat=cat_clean,
            sort=sort_clean,
            offset=eff_offset,
            limit=eff_limit,
        )
        return _build_response(
            res.get("items", []),
            int(res.get("total", 0)),
            eff_offset,
            eff_limit,
            bool(res.get("offline", False)),
            cats,
            source_clean,
            sort_clean,
        )

    if source_clean == "lametric":
        cats = getattr(providers, "LAMETRIC_CATEGORIES", UI_CATEGORIES) if providers else UI_CATEGORIES
        if providers is None:
            return _build_response([], 0, eff_offset, eff_limit, True, cats, source_clean, sort_clean)
        eff_cat = "Popular" if cat_clean in ("", "all", "popular") else cat_clean
        res = providers.search_lametric(
            q_en=_english_search_query(q),
            cat=eff_cat,
            offset=eff_offset,
            limit=eff_limit,
            animated_only=anim_flag,
        )
        return _build_response(
            res.get("items", []),
            int(res.get("total", 0)),
            eff_offset,
            eff_limit,
            bool(res.get("offline", False)),
            cats,
            source_clean,
            sort_clean,
        )

    groups = _expand_query_groups(q)

    if source_clean == "pixel-frames":
        cats = getattr(providers, "PIXEL_FRAMES_CATEGORIES", UI_CATEGORIES) if providers else UI_CATEGORIES
        pf_items: list[dict] = []
        pf_offline = True
        if providers is not None:
            try:
                pf_items, pf_offline = providers.load_pixel_frames(data_dir, refresh=refresh)
            except Exception:
                pf_items, pf_offline = [], True
        curated_pf = {it["id"]: it for it in CURATED_FEATURED if it.get("source") == "pixel-frames"}
        merged_items: list[dict] = []
        if pf_items:
            for it in pf_items:
                cur = curated_pf.get(it.get("id"))
                if cur is not None:
                    merged_items.append({
                        **it,
                        "title": cur["title"],
                        "tags": list(cur["tags"]),
                        "category": cur["category"],
                        "url": cur["url"],
                        "featured": True,
                        "animated": it.get("animated", True),
                    })
                else:
                    merged_items.append(it)
        else:
            merged_items = [{**it, "animated": True} for it in curated_pf.values()]
        matched = [it for it in merged_items if _matches_item(it, cat_clean, groups, anim_flag)]
        matched.sort(key=lambda it: (0 if it.get("animated", True) else 1, 0 if it.get("featured") else 1))
        page = matched[eff_offset : eff_offset + eff_limit]
        return _build_response(page, len(matched), eff_offset, eff_limit, pf_offline, cats, source_clean, sort_clean)

    noto_items, offline = _load_noto_items(data_dir, refresh=refresh)

    if source_clean == "noto":
        matched = [it for it in noto_items if _matches_item(it, cat_clean, groups, anim_flag)]
        page = matched[eff_offset : eff_offset + eff_limit]
        return _build_response(page, len(matched), eff_offset, eff_limit, offline, UI_CATEGORIES, source_clean, sort_clean)

    featured_ids = {it["id"] for it in CURATED_FEATURED}
    extra_pf: list[dict] = []
    if providers is not None:
        try:
            pf_items, _pf_offline = providers.load_pixel_frames(data_dir, refresh=refresh)
            extra_pf = [it for it in pf_items if it.get("id") not in featured_ids]
        except Exception:
            extra_pf = []
    all_items = CURATED_FEATURED + extra_pf + noto_items + LEGACY_PIXEL_ITEMS
    matched = [it for it in all_items if _matches_item(it, cat_clean, groups, anim_flag)]
    demote_smileys = (cat_clean == "all") and not groups
    matched.sort(key=lambda it: _catalog_rank(it, demote_smileys=demote_smileys))
    page = matched[eff_offset : eff_offset + eff_limit]
    return _build_response(page, len(matched), eff_offset, eff_limit, offline, UI_CATEGORIES, source_clean, sort_clean)


def pick_random_featured(exclude_ids: set[str] | list[str] | None = None) -> dict:
    """Pick 1 random item from CURATED_FEATURED, excluding given IDs when possible."""
    excluded = set(exclude_ids) if exclude_ids else set()
    pool = [it for it in CURATED_FEATURED if it.get("id") not in excluded]
    if not pool:
        pool = CURATED_FEATURED
    return dict(random.choice(pool))

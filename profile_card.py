"""Render the profile card shown by the profile command."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from profile_tracking import ProfileRecord, ProfileStats


ASSET_DIR = Path(__file__).resolve().parent / "assets" / "profile"
BACKGROUND = (41, 42, 47)
FOREGROUND = (255, 255, 255)
WIDTH = 1280
HEIGHT = 1060


def build_profile_card(display_name: str, avatar_bytes: bytes, stats: ProfileStats) -> BytesIO:
    """Draw a profile image with the reference layout and current statistics."""
    regular_path = ASSET_DIR / "DejaVuSans.ttf"
    bold_path = ASSET_DIR / "DejaVuSans-Bold.ttf"
    fonts = {
        "title": ImageFont.truetype(str(bold_path), 34),
        "heading": ImageFont.truetype(str(bold_path), 27),
        "name": ImageFont.truetype(str(bold_path), 24),
        "body": ImageFont.truetype(str(regular_path), 27),
        "detail": ImageFont.truetype(str(regular_path), 17),
    }

    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rectangle((393, 0, 867, HEIGHT - 1), fill="white")

    with Image.open(BytesIO(avatar_bytes)) as source:
        avatar = ImageOps.fit(
            source.convert("RGB"), (100, 100), method=Image.Resampling.LANCZOS
        )
    mask = Image.new("L", (400, 400), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 399, 399), fill=255)
    image.paste(avatar, (58, 50), mask.resize((100, 100), Image.Resampling.LANCZOS))

    def fitted_text(
        xy: tuple[int, int],
        text: str,
        font: ImageFont.FreeTypeFont,
        width: int,
    ) -> None:
        while draw.textlength(text, font=font) > width and font.size > 12:
            font = font.font_variant(size=font.size - 1)
        if draw.textlength(text, font=font) > width:
            while text and draw.textlength(f"{text}…", font=font) > width:
                text = text[:-1]
            text = f"{text}…" if text else ""
        draw.text(xy, text, font=font, fill=FOREGROUND, anchor="lt")

    fitted_text((175, 78), display_name, fonts["name"], 215)

    with Image.open(ASSET_DIR / "icons.png") as sprite:
        icons = [
            sprite.crop((36 * i, 0, 36 * (i + 1), 36))
            for i in range(5)
        ]

    def icon(index: int, x: int, y: int) -> None:
        image.paste(icons[index], (x, y))

    fitted_text((58, 230), "Pokemon Catches", fonts["title"], 335)
    fitted_text((58, 289), f"Total: {stats.catches:,}", fonts["body"], 325)
    for index, (sprite, label, count) in enumerate((
        (0, "Shiny", stats.shiny_catches),
        (1, "Low IV", stats.low_iv_catches),
        (2, "High IV", stats.high_iv_catches),
        (3, "Gmax", stats.gmax_catches),
        (4, "Missingno", stats.missingno_catches),
    )):
        y = 328 + index * 45
        icon(sprite, 57, y)
        fitted_text((100, y + 6), f"{label}: {count:,}", fonts["body"], 280)

    def record(y: int, icon_index: int, title: str, value: ProfileRecord | None) -> None:
        icon(icon_index, 895, y)
        fitted_text((937, y + 4), title, fonts["heading"], 331)
        if value is None:
            fitted_text((937, y + 43), "None yet", fonts["detail"], 330)
            return
        name = f"Level {value.level} {value.pokemon}" if value.level is not None else value.pokemon
        fitted_text((937, y + 43), name, fonts["detail"], 330)
        gender = {"♂": "Male", "♀": "Female"}.get(value.gender)
        detail = f"{gender} | {value.iv:.2f}%" if gender else f"{value.iv:.2f}%"
        fitted_text((937, y + 63), detail, fonts["detail"], 330)

    record(222, 2, "Highest IV:", stats.highest_iv)
    record(346, 1, "Lowest IV:", stats.lowest_iv)
    record(470, 0, "Highest Shiny IV:", stats.highest_shiny_iv)
    record(594, 0, "Lowest Shiny IV:", stats.lowest_shiny_iv)
    icon(0, 895, 694)
    fitted_text((937, 700), f"Box Shiny: {stats.shiny_unboxes:,}", fonts["heading"], 331)

    fitted_text((58, 780), "Pokemon Unboxings", fonts["heading"], 330)
    for index, text in enumerate((
        f"Total: {stats.pokemon_unboxed:,}",
        f"Low IV: {stats.low_iv_unboxes:,}",
        f"High IV: {stats.high_iv_unboxes:,}",
    )):
        fitted_text((58, 824 + index * 44), text, fonts["body"], 325)
    record(780, 2, "Highest Box IV:", stats.highest_unboxed_iv)
    record(904, 1, "Lowest Box IV:", stats.lowest_unboxed_iv)

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    return output

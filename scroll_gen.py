import io
import random
import textwrap
import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps

FONT_REG = "assets/font.ttf"
FONT_BOLD = "assets/font_bold.ttf"

def _load_font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()

async def fetch_avatar(url: str) -> Image.Image | None:
    if not url:
        return None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        pass
    return None

async def generate_profile_scroll(
    name: str,
    games: str,
    rank: str,
    bio: str,
    avatar_url: str = None,
    is_vip: bool = False,
    status_text: str = "",
    matches_count: int = 0
) -> io.BytesIO:
    W, H = 820, 460
    # Базовый цвет состаренного пергамента
    bg_color = (236, 222, 194)
    img = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    # Легкая текстура зерна пергамента
    rng = random.Random(42)
    for _ in range(3500):
        x = rng.randint(0, W - 1)
        y = rng.randint(0, H - 1)
        delta = rng.randint(-14, 10)
        r = max(0, min(255, bg_color[0] + delta))
        g = max(0, min(255, bg_color[1] + delta))
        b = max(0, min(255, bg_color[2] + delta))
        img.putpixel((x, y), (r, g, b))

    # Внешняя и внутренняя рамки свитка
    border_outer = (92, 62, 34)
    border_inner = (212, 175, 55) if is_vip else (138, 98, 56)
    draw.rectangle([10, 10, W - 11, H - 11], outline=border_outer, width=6)
    draw.rectangle([22, 22, W - 23, H - 23], outline=border_inner, width=3)

    # Уголки-заклепки
    for cx, cy in [(22, 22), (W - 23, 22), (22, H - 23), (W - 23, H - 23)]:
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=border_inner, outline=border_outer, width=2)

    # Аватарка в круглой рамке слева
    av_size = 135
    av_x, av_y = 48, 52
    draw.ellipse([av_x - 5, av_y - 5, av_x + av_size + 5, av_y + av_size + 5], fill=border_inner, outline=border_outer, width=3)

    avatar_img = await fetch_avatar(avatar_url)
    if avatar_img:
        avatar_img = ImageOps.fit(avatar_img, (av_size, av_size), centering=(0.5, 0.5))
        mask = Image.new("L", (av_size, av_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, av_size, av_size), fill=255)
        img.paste(avatar_img, (av_x, av_y), mask)
    else:
        draw.ellipse([av_x, av_y, av_x + av_size, av_y + av_size], fill=(180, 155, 120))

    # Шрифты и цвета чернил
    f_title = _load_font(FONT_BOLD, 36)
    f_sub = _load_font(FONT_BOLD, 23)
    f_text = _load_font(FONT_REG, 21)
    f_small = _load_font(FONT_REG, 18)

    ink_dark = (43, 27, 14)
    ink_accent = (135, 36, 24) if is_vip else (98, 56, 24)
    ink_muted = (95, 72, 48)

    tx = 210
    # Заголовок и VIP-метка
    header = f"✦ {name}" if is_vip else name
    draw.text((tx, 46), header[:30], font=f_title, fill=ink_dark)

    if status_text:
        draw.text((tx, 86), status_text[:48], font=f_small, fill=ink_muted)

    # Разделительная линия
    draw.line([(tx, 114), (W - 45, 114)], fill=border_inner, width=2)

    # Рейтинг и мэтчи
    draw.text((tx, 126), f"Ранг / Опыт: {rank[:35]}", font=f_sub, fill=ink_accent)
    draw.text((tx, 156), f"Взаимных союзов (мэтчей): {matches_count}", font=f_small, fill=ink_muted)

    # Дисциплины (игры)
    draw.text((48, 212), "Дисциплины:", font=f_sub, fill=ink_dark)
    games_wrapped = textwrap.fill(games, width=54)
    draw.text((220, 214), games_wrapped[:110], font=f_text, fill=ink_accent)

    # Разделитель перед описанием
    draw.line([(48, 265), (W - 48, 265)], fill=border_inner, width=2)

    # Блок О себе
    draw.text((48, 278), "Летопись о себе:", font=f_sub, fill=ink_dark)
    bio_lines = textwrap.wrap(bio, width=68)[:5]
    y_bio = 308
    for line in bio_lines:
        draw.text((48, y_bio), line, font=f_text, fill=ink_dark)
        y_bio += 24

    # Нижняя печать
    footer_txt = "FOUNDER OF SOULS • СВИТОК ГИЛЬДИИ"
    draw.text((W - 42, H - 46), footer_txt, font=f_small, fill=ink_muted, anchor="ra")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

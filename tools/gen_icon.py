#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成启动图标：红底白字“法律手册”2×2 排版。
输出：
  mipmap-<d>/ic_launcher.png        方形圆角（旧版直接用位图）
  mipmap-<d>/ic_launcher_round.png  圆形（旧版直接用位图）
  mipmap-<d>/ic_foreground.png      自适应图标前景（透明底，白字，红底由 background 提供）
另写 icon-1024.png 作为应用商店大图。

布局要点：四字收在一个居中的 2×2 区块内，四周留出安全边距，
避免贴边、被圆角/圆形/自适应图标蒙版裁掉。
"""
import os
from PIL import Image, ImageDraw, ImageFont

RED = (140, 28, 19, 255)
WHITE = (255, 255, 255, 255)
FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"
FONT_INDEX = 2  # Noto Sans CJK SC Black
CHARS = ["法", "律", "手", "册"]

# 密度 -> (方形/圆形位图边长, 自适应前景边长)
DENSITIES = {
    "mdpi":    (48, 108),
    "hdpi":    (72, 162),
    "xhdpi":   (96, 216),
    "xxhdpi":  (144, 324),
    "xxxhdpi": (192, 432),
}

RES = os.path.join(os.path.dirname(__file__), "..", "app", "src", "main", "res")
BIG = 1024


def load_font(size):
    return ImageFont.truetype(FONT_PATH, size, index=FONT_INDEX)


def draw_chars(canvas, S, box_frac, cell_font_frac):
    """在居中的 2×2 区块内绘制白色四字。
    box_frac: 2×2 区块边长占画布比例；cell_font_frac: 字号占单格比例。
    """
    d = ImageDraw.Draw(canvas)
    box = S * box_frac
    origin = (S - box) / 2
    cell = box / 2
    fsize = int(cell * cell_font_frac)
    font = load_font(fsize)
    centers = [
        (origin + cell * 0.5, origin + cell * 0.5),
        (origin + cell * 1.5, origin + cell * 0.5),
        (origin + cell * 0.5, origin + cell * 1.5),
        (origin + cell * 1.5, origin + cell * 1.5),
    ]
    for ch, (cx, cy) in zip(CHARS, centers):
        bb = d.textbbox((0, 0), ch, font=font)
        w = bb[2] - bb[0]
        h = bb[3] - bb[1]
        d.text((cx - w / 2 - bb[0], cy - h / 2 - bb[1]), ch, font=font, fill=WHITE)


def make_square(S):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = int(S * 0.22)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=radius, fill=RED)
    draw_chars(img, S, box_frac=0.64, cell_font_frac=0.78)
    return img


def make_round(S):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([0, 0, S - 1, S - 1], fill=RED)
    # 圆形内接空间有限，区块再收一些，四角不压圆周
    draw_chars(img, S, box_frac=0.54, cell_font_frac=0.76)
    return img


def make_foreground(S):
    """自适应前景：透明底，白字收在中央安全区（约 66% 直径）内。"""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_chars(img, S, box_frac=0.48, cell_font_frac=0.76)
    return img


def render(base_img, size):
    if base_img.size[0] == size:
        return base_img
    return base_img.resize((size, size), Image.LANCZOS)


def main():
    square_big = make_square(BIG)
    round_big = make_round(BIG)
    fg_big = make_foreground(BIG)

    # 商店大图（方形圆角）
    out_root = os.path.join(os.path.dirname(__file__), "..")
    square_big.save(os.path.join(out_root, "icon-1024.png"))

    for density, (icon_s, fg_s) in DENSITIES.items():
        mdir = os.path.join(RES, f"mipmap-{density}")
        os.makedirs(mdir, exist_ok=True)
        render(square_big, icon_s).save(os.path.join(mdir, "ic_launcher.png"))
        render(round_big, icon_s).save(os.path.join(mdir, "ic_launcher_round.png"))
        render(fg_big, fg_s).save(os.path.join(mdir, "ic_foreground.png"))
        print(f"{density}: icon {icon_s}px, foreground {fg_s}px")

    # 预览（第三块叠一层红色底，模拟自适应图标实际效果）
    preview = Image.new("RGBA", (BIG * 3 + 40, BIG), (240, 240, 240, 255))
    preview.paste(square_big, (0, 0), square_big)
    preview.paste(round_big, (BIG + 20, 0), round_big)
    fg_on_bg = Image.new("RGBA", (BIG, BIG), RED)
    fg_on_bg.paste(fg_big, (0, 0), fg_big)
    preview.paste(fg_on_bg, (2 * BIG + 40, 0), fg_on_bg)
    preview.save(os.path.join(out_root, "icon_preview.png"))
    print("preview -> icon_preview.png")


if __name__ == "__main__":
    main()

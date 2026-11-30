"""Draws the BB2Editor icon (a save disk with a pencil) and writes assets/BB2Editor.ico + .png."""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets")
S = 1024  # draw large, then downscale for smooth edges


def draw():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # background tile
    d.rounded_rectangle((32, 32, S - 32, S - 32), radius=200, fill=(24, 27, 36))
    d.rounded_rectangle((32, 32, S - 32, S - 32), radius=200, outline=(64, 200, 230), width=24)
    # disk body
    x0, y0, x1, y1 = 210, 200, 814, 824
    d.polygon([(x0, y0), (x1 - 110, y0), (x1, y0 + 110), (x1, y1), (x0, y1)], fill=(232, 236, 242))
    # shutter
    d.rectangle((330, y0, 650, 390), fill=(60, 70, 90))
    d.rectangle((540, 230, 610, 360), fill=(232, 236, 242))
    # label
    d.rounded_rectangle((290, 500, 734, 770), radius=30, fill=(40, 150, 200))
    for y in (570, 630, 690):
        d.rectangle((340, y, 684, y + 22), fill=(220, 245, 255))
    # pencil, diagonal across the lower right
    pen = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    p = ImageDraw.Draw(pen)
    p.rectangle((470, 420, 560, 840), fill=(250, 190, 40))
    p.rectangle((470, 420, 560, 470), fill=(230, 90, 90))
    p.polygon([(470, 840), (560, 840), (515, 940)], fill=(240, 215, 170))
    p.polygon([(500, 905), (530, 905), (515, 940)], fill=(30, 30, 30))
    pen = pen.rotate(-40, resample=Image.BICUBIC, center=(515, 680), translate=(150, -30))
    im.alpha_composite(pen)
    return im


def main():
    os.makedirs(OUT, exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(OUT, "BB2Editor.png"))
    big.save(os.path.join(OUT, "BB2Editor.ico"),
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", os.path.abspath(OUT))


if __name__ == "__main__":
    main()

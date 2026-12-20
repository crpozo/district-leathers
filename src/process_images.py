#!/usr/bin/env python3
"""Turn the full-resolution AI photos (src/img/fullres) into the demo assets (src/img).

Flat product shots -> grayscale + alpha PNG (background removed by distance to white).
On-model shots (generated in neutral grey) -> original color JPEG + alpha mask of the garment only
(low saturation, mid luminance, flood-filled from a seed inside the garment, trimmed above/below).
The demo recolors them in the browser keeping each pixel's shading.
"""
import os, sys
from PIL import Image, ImageFilter, ImageOps, ImageChops, ImageDraw
import numpy as np
ROOT = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(ROOT, 'img', 'fullres'); OUT = os.path.join(ROOT, 'img')

FLAT = {'jacket': 40, 'pants': 62, 'pants_cow': 62, 'seats': 62, 'sofa': 48}   # white-distance threshold
MODEL = {'m_jacket': ((0.5, 0.40), 0.0, 1.0), 'm_pants_f': ((0.5, 0.62), 0.262, 0.955), 'm_pants_b': ((0.5, 0.60), 0.232, 0.935),
         'mm_jacket': ([(0.3, 0.45), (0.7, 0.45)], 0.0, 1.0), 'mm_jacket_shirt': ([(0.3, 0.5), (0.7, 0.5)], 0.0, 1.0), 'mm_jacket_hood': ([(0.25, 0.5), (0.78, 0.5)], 0.0, 1.0), 'mm_pants_b': ([(0.38, 0.6), (0.5, 0.6)], 0.26, 0.93), 'mm_pants_f': ([(0.42, 0.6), (0.58, 0.6)], 0.10, 0.93),
         'm_jacket_hood': ([(0.27, 0.45), (0.73, 0.45)], 0.0, 1.0), 'm_jacket_puffy': ([(0.27, 0.45), (0.73, 0.45)], 0.0, 1.0)}  # seed, top, bottom

def flat(name, th):
    im = Image.open(f'{SRC}/{name}.png').convert('RGB')
    a = np.asarray(im).astype(np.float32)
    dist = np.sqrt(((255 - a) ** 2).sum(axis=2))
    al = Image.fromarray((np.clip((dist - th) / 36, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    g = ImageOps.grayscale(im).convert('LA'); g.putalpha(al)
    bbox = al.point(lambda v: 255 if v > 40 else 0).getbbox(); x0, y0, x1, y1 = bbox; m = 24
    g.crop((max(0, x0 - m), max(0, y0 - m), min(im.width, x1 + m), min(im.height, y1 + m))).save(f'{OUT}/{name}.png', optimize=True)
    print(name, os.path.getsize(f'{OUT}/{name}.png') // 1024, 'KB')

WIDE = {'m_jacket_puffy', 'mm_jacket'}  # darker folds and lighter highlights than the others

def model(name, seed, top, bot):
    im = Image.open(f'{SRC}/{name}.png').convert('RGB')
    if im.width > 900: im = im.resize((896, round(im.height * 896 / im.width)), Image.LANCZOS)
    w, h = im.size
    a = np.asarray(im).astype(np.float32) / 255
    mx = a.max(2); mn = a.min(2); sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    lum = .2126 * a[..., 0] + .7152 * a[..., 1] + .0722 * a[..., 2]
    wide = name in WIDE
    hi = {'mm_jacket': 0.84, 'mm_jacket_hood': 0.64, 'mm_pants_b': 0.64, 'mm_jacket_shirt': 0.68}.get(name, 0.70 if wide else 0.80)
    m = (sat < (0.22 if wide else 0.16)) & (lum > (0.10 if wide else 0.17)) & (lum < hi)
    mi = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(11)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(7))
    mi = mi.point(lambda v: 255 if v > 110 else 0)
    if name in ('mm_jacket', 'mm_jacket_hood', 'mm_pants_b', 'mm_jacket_shirt'):  # close small holes left by highlights on the sleeves
        mi = mi.filter(ImageFilter.MaxFilter(25)).filter(ImageFilter.MinFilter(25))
    seeds = seed if isinstance(seed, list) else [seed]
    comp = Image.new('L', (w, h), 0)
    for sd in seeds:
        sx, sy = int(w * sd[0]), int(h * sd[1])
        if mi.getpixel((sx, sy)) == 0:
            arr = np.asarray(mi); ys, xs = np.nonzero(arr); i = int(np.argmin((ys - sy) ** 2 + (xs - sx) ** 2)); sy, sx = int(ys[i]), int(xs[i])
        one = mi.copy(); ImageDraw.floodfill(one, (sx, sy), 128); comp = ImageChops.lighter(comp, one.point(lambda v: 255 if v == 128 else 0))
    inv = comp.point(lambda v: 0 if v else 255)
    for c in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        if inv.getpixel(c) == 255: ImageDraw.floodfill(inv, c, 128)
    comp = ImageChops.lighter(comp, inv.point(lambda v: 255 if v == 255 else 0))
    px = comp.load()
    for y in range(h):
        if y < int(h * top) or y > int(h * bot):
            for x in range(w): px[x, y] = 0
    comp = comp.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.6))
    mask = Image.new('RGBA', (w, h), (0, 0, 0, 0)); mask.putalpha(comp); mask.save(f'{OUT}/{name}_mask.png', optimize=True)
    im.save(f'{OUT}/{name}_base.jpg', quality=86, optimize=True)
    print(name, os.path.getsize(f'{OUT}/{name}_base.jpg') // 1024, 'KB base,', os.path.getsize(f'{OUT}/{name}_mask.png') // 1024, 'KB mask')

def exotic(name, th=80, width=1100):
    im = Image.open(f'{SRC}/{name}.png').convert('RGB')
    a = np.asarray(im).astype(np.float32); dist = np.sqrt(((255 - a) ** 2).sum(axis=2))
    al = Image.fromarray((np.clip((dist - th) / 36, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.0))
    g = ImageOps.grayscale(im).convert('LA'); g.putalpha(al)
    x0, y0, x1, y1 = al.point(lambda v: 255 if v > 40 else 0).getbbox(); m = 16
    g = g.crop((max(0, x0 - m), max(0, y0 - m), min(im.width, x1 + m), min(im.height, y1 + m)))
    g = g.resize((width, round(g.height * width / g.width)), Image.LANCZOS); g.save(f'{OUT}/{name}.png', optimize=True)
    print(name, g.size, os.path.getsize(f'{OUT}/{name}.png') // 1024, 'KB')

def plain(name, height=900, quality=84):
    im = Image.open(f'{SRC}/{name}.png').convert('RGB'); w, h = im.size
    im.resize((round(w * height / h), height), Image.LANCZOS).save(f'{OUT}/{name}.jpg', quality=quality, optimize=True)
    print(name, os.path.getsize(f'{OUT}/{name}.jpg') // 1024, 'KB')

if __name__ == '__main__':
    for n, th in FLAT.items(): flat(n, th)
    exotic('exotic_skin')
    plain('sample_jacket'); plain('sample_sketch', quality=80)
    for n, (seed, top, bot) in MODEL.items(): model(n, seed, top, bot)

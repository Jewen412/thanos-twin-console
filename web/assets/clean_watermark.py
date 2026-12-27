# -*- coding: utf-8 -*-
"""清除残留背景：先抹除水印角标，再从四周边界洪水填充近中性浅色背景为透明。"""
from PIL import Image
import os
from collections import deque

ASSETS = os.path.dirname(os.path.abspath(__file__))

for n in range(1, 8):
    path = os.path.join(ASSETS, f"char{n}.png")
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    px = im.load()

    # 1) 水印角标框 + 左下角残留背景板置透明（保留粉色主体）
    def pinkish(p):
        r, g, b = p[:3]
        return r > g + 25 and r > b + 18

    x1, x2 = 0, min(160, w)
    y1, y2 = max(0, h - 110), h - 1
    for x in range(x1, x2):
        for y in range(y1, y2):
            r, g, b, a = px[x, y]
            if a != 0 and (not pinkish(px[x, y]) or (r + g + b) < 150):
                px[x, y] = (r, g, b, 0)

    # 2) 洪水填充边界连通的近中性浅色（残留影棚背景）
    def bg_like(p):
        r, g, b, a = p
        if a == 0:
            return False
        return max(r, g, b) > 165 and (max(r, g, b) - min(r, g, b)) < 38

    visited = [[False] * w for _ in range(h)]
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg_like(px[x, y]):
                q.append((x, y)); visited[y][x] = True
    for y in range(h):
        for x in (0, w - 1):
            if bg_like(px[x, y]) and not visited[y][x]:
                q.append((x, y)); visited[y][x] = True

    cleared = 0
    while q:
        x, y = q.popleft()
        r, g, b, a = px[x, y]
        px[x, y] = (r, g, b, 0)
        cleared += 1
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx] and bg_like(px[nx, ny]):
                visited[ny][nx] = True
                q.append((nx, ny))

    im.save(path)
    print(f"char{n}.png flood_clear={cleared}")

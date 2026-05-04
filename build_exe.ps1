$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

python -m pip install -r .\requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -c @"
from PIL import Image, ImageDraw
sizes = [256, 128, 64, 32, 16]
imgs = []
for sz in sizes:
    img = Image.new('RGBA', (sz, sz), (255,255,255,0))
    d = ImageDraw.Draw(img)
    pad = int(sz * 0.08)
    r = int(sz * 0.13)
    d.rounded_rectangle([pad, pad, sz-pad, sz-pad], radius=r, fill=(20,20,20,255))
    # T-shaped pin: horizontal bar on top + vertical needle
    cx = sz // 2
    pw = max(3, sz // 12)
    bar_y = int(sz * 0.24)
    bar_h = max(3, int(sz * 0.14))
    bar_x0 = int(sz * 0.20)
    bar_x1 = sz - int(sz * 0.20)
    # Horizontal bar (T top)
    d.rectangle([bar_x0, bar_y, bar_x1, bar_y + bar_h], fill=(255,255,255,255))
    # Vertical needle (T stem)
    needle_top = bar_y + bar_h
    needle_bot = sz - int(sz * 0.16)
    d.rectangle([cx - pw//2, needle_top, cx + pw//2, needle_bot], fill=(255,255,255,255))
    imgs.append(img)
imgs[0].save('icon.ico', format='ICO', sizes=[(s,s) for s in sizes], append_images=imgs[1:])
imgs[0].save('icon.png')
print('icon.ico generated')
"@
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m PyInstaller --noconfirm --windowed --onefile `
    --name WinPin `
    --icon .\icon.ico `
    --add-data "icon.png;." `
    .\winpin.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Built: $PSScriptRoot\dist\WinPin.exe"

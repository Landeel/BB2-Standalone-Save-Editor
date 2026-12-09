# BB2-Standalone-Save-Editor
PLEASE READ THE README FILE I AM NOT RESPONSIBLE FOR CORRUPTED SAVES IF YOU DO NOT FOLLOW THE GUIDE. Please report any bugs to @scryone on discord

BB2 Editor - save editor for the Pokemon Black 2 ROM hack "Boundless Black 2"
================================================================================

No install needed. Unzip anywhere and double-click BB2Editor.exe.

WEB VERSION
- Use it in the browser: https://landeel.github.io/BB2-Standalone-Save-Editor/
- Or download BB2Editor-web.html from the releases page and open it; it works
  offline. Same features as the exe. Your ROM and save stay on your computer.
- You download the edited save instead of it being written in place: put the
  downloaded file back in DeSmuME's Battery folder (close the game first).

FIRST RUN
- If the exe is in (or next to) the folder that holds your "Boundless Black 2.nds",
  it finds the ROM automatically. Otherwise it asks you to pick it once.
  (The ROM is NOT included; you need your own copy.)
- It looks for DeSmuME X432R\Battery\Boundless Black 2.dsv next to it.
  Otherwise use "Open save..." and pick your .dsv or .sav file.
- It remembers the ROM and the last save in bb2editor.ini, next to the exe.

USING IT
- Pokemon tab: party and all 40 boxes. Edit species, level, nature, ability,
  item, ball, moves/PP, IVs/EVs, shiny and more, then click "Apply changes".
  Copy / Paste / Clear move Pokemon between slots.
- Bag tab: edit the Items, Key Items, TMs & HMs, Medicine and Berries pockets.
- Pokédex tab: the whole National Dex; set any entry to not seen, seen or caught.
- Trainer tab: name, gender, IDs, rival's name, play time, badges, money (max 9,999,999) and Battle Points (max 9,999), then
  click Apply.
- Click Save when you're done. The first save each session leaves a timestamped
  .bak copy of the original next to the file.

IMPORTANT
- Close the game in DeSmuME before saving. DeSmuME keeps the save in memory and
  overwrites your edits when it exits.
- Boundless Black 2 has an anti-tamper seal (a SHA-256 of the main save stored in
  its B2DEXEXT data). The editor re-seals it on every save. Other save editors
  don't, which is why the game calls their edited saves "corrupted".
- There's no legality checking.

The source\ folder has the Python source, if you'd rather run it with Python 3
(python app.py).

# BB2 Editor

A save editor for the Pokémon Black 2 ROM hack **Boundless Black 2**. It works like PKHeX, but it understands the hack's expanded save.

## Run it
Double-click `Run BB2 Editor.bat`, or run `python app.py`. Requires Python 3 (tkinter is included).

The editor finds `Boundless Black 2.nds` in the folder above it and uses that ROM for every name list: species, moves, abilities, items and natures. It also opens `DeSmuME X432R\Battery\Boundless Black 2.dsv` automatically when it's there.

**Close the game in DeSmuME before saving.** DeSmuME keeps the save in memory and will overwrite your edits. The first save in a session leaves a timestamped `.bak` copy next to the file.

## What it edits
- **Party and all 40 boxes:** species, nickname, level, nature, ability (including the hack's abilities above #255), held item, ball, friendship, form, shiny, moves/PP, IVs and EVs. You can also Copy, Paste or Clear slots. Party stats are recalculated automatically.
- **Bag:** Items, Key Items, TMs & HMs, Medicine and Berries pockets.
- **Money & BP:** money (u32 at 0x21100, max 9,999,999) and Battle Points (u16 at 0x21B00, max 9,999).

## How the Boundless Black 2 save differs from vanilla Black 2
| | Vanilla B2 | Boundless Black 2 |
|---|---|---|
| Save size | 512 KB | 1 MB |
| Boxes | 24 | 40 (boxes 25–40 at 0x25F00, names at 0x35F00) |
| Checksum table | 0x25F00, 74 entries | 0x36200, 90 entries (CRC at 0x362C2) |
| Copies | one | main at 0x00000 + identical mirror at 0xC5000 |
| Abilities > 255 | n/a | bytes 0x43–0x47 of the Pokémon = `01 'B2A' <high byte>` |
| Extra data | — | `B2DEXEXT` (two slots, 0x80000/0xA0000) and `B2DEXNAV` (0xC0000/0xC1000) |
| Anti-tamper seal | — | The live B2DEXEXT slot stores a SHA-256 of the whole main save. The editor recomputes it on every save; otherwise the game says the save is corrupted. |

### The seal (from the hack's ARM9 code, functions 0x22031A6 and 0x2202C34)
The live B2DEXEXT slot is the one whose header counter (u32 at +0x14) equals the main save counter (u32 at 0x362B4). Its header holds two hashes:
- **+0x34, binding:** `SHA256("B2DEX-native-v2\0" + for each of the 90 blocks: le32(index) + le32(length) + data + save[0x36200:0x362C4])`
- **+0x54, self:** `SHA256(the 0x80-byte header with +0x54..+0x74 zeroed + payload)`. The payload length is the u32 at +0x0C.

Files: `rom.py` (NDS/NARC/text reader), `gamedata.py` (names, base stats, EXP curves), `pk5.py` (Pokémon encryption and fields), `save5.py` (save layout and checksums), `app.py` (UI).

## Pokédex

The flags are kept three times and must agree:

1. the original block at `0x21400` (0x4DC bytes, magic `0xBEEFCAFE`), for species 1-649: bit `species - 1`, nine fields of
   0x54 bytes from `0x08`, then language flags at `0x328` (bit `(species - 1) * 7 + language`, species 1-493);
2. the hack's dex, at the start of the live B2DEXEXT payload, for every species: bit `species`, nine fields of 0x200 bytes,
   seven language fields from `0x1200`, and at `0x2000` a u16 per species with the form the dex shows (`0xFFFF` = not seen);
3. a copy of the original block at `0x4000` in the same payload.

The nine fields: caught; seen male/genderless, female, shiny male, shiny female; and the same four for which one the dex
shows (exactly one is set for a seen species). The payload is covered by the B2DEXEXT seal.

## Trainer

Block `0x19400`: name at `+0x04` (7 characters), TID `+0x14`, SID `+0x16`, language `+0x1E`, gender `+0x21`, play time `+0x24`
(u16 hours, u8 minutes, u8 seconds). Badges are bit flags at `0x21104`; the rival's name is at `0x23BA4`.

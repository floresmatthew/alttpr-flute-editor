# A Link to the Past flute tune editor

A small browser tool for writing custom tunes for the ocarina (flute) sound effect in *The Legend of Zelda: A Link to the Past*.

- `web/index.html` is the editor: compose on a staff, see the hex and the bytes left in the 21-byte slot, then copy the hex or patch your own ROM.
- `web/hex-format.html` explains how the bytes are laid out.

Patch ROM reads your ROM in the browser and downloads a patched copy. Nothing is uploaded, and no ROM data is in this repository. Test patched ROMs in an emulator.

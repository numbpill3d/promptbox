# promptbox

A tiny 1-bit prompt jar for your desktop, shaped like a classic Macintosh
window and about the size of a calculator widget. Save the prompts you reuse,
click one, and it's on your clipboard.

It isn't built on Electron. It's one Python file using PyQt6, and it runs
natively on Wayland and X11.

<p>
  <img src="screenshots/list.png" width="280" alt="Prompt list">
  <img src="screenshots/fill.png" width="280" alt="Filling in blanks">
  <img src="screenshots/edit.png" width="280" alt="Editing a prompt">
</p>

<img src="screenshots/shade.png" width="280" alt="Rolled up to the title bar">

## What it does

- **Click** a prompt to copy it.
- **Blanks:** write `{{topic}}` anywhere in a prompt. Clicking it opens a
  short form for each blank, then copies the finished text. Entries marked
  `{ }` in the list have blanks.
- **Search:** start typing anywhere in the list. It matches titles, text, folder names, and tags.
- **Folders and tags:** choose or type a folder in the editor and enter tags separated by commas. Combine the two filters above the list to narrow your prompts.
- **Double-click** to edit, **right-click** for copy raw / duplicate / delete.
- **Roll up:** the right title-bar box (or double-clicking the title) rolls
  the window up to just its title bar, like the old windowshade.
- **One window only:** opening it again brings back the one already running.

### Keys

| Key | Action |
| --- | --- |
| Enter | copy selected |
| Ctrl+N | new prompt |
| F2 / Ctrl+E | edit selected |
| Del | delete (Ctrl+Z undoes it) |
| Ctrl+S | save while editing |
| Ctrl+F | search |
| Esc | back / clear search |
| Ctrl+Q | quit |

## Install

Needs Python 3 and PyQt6 (`sudo pacman -S python-pyqt6`,
`sudo apt install python3-pyqt6`, or `pip install PyQt6`).

```bash
git clone https://github.com/numbpill3d/promptbox.git ~/promptbox
chmod +x ~/promptbox/promptbox.py
mkdir -p ~/.local/bin ~/.local/share/applications
ln -sf ~/promptbox/promptbox.py ~/.local/bin/promptbox
tee ~/.local/share/applications/promptbox.desktop >/dev/null <<DESKTOP
[Desktop Entry]
Type=Application
Name=Promptbox
Comment=Tiny 1-bit jar for reusable prompts
Exec=$HOME/.local/bin/promptbox
Icon=accessories-text-editor
Terminal=false
Categories=Utility;
StartupWMClass=promptbox
DESKTOP
```

Then run `promptbox`, or open **Promptbox** from your app launcher.

It looks best with [Terminus](https://terminus-font.sourceforge.net/) or
Terminess Nerd Font installed. Otherwise it falls back to your monospace font.

## Data

Prompts are stored as plain JSON in
`~/.local/share/promptbox/prompts.json` (or under `$XDG_DATA_HOME`).
Saves are atomic, so a crash won't leave a half-written file. If the file
is ever unreadable, it is moved aside to `prompts.broken.json` rather than
overwritten.

## Notes

- Copied text stays on the clipboard while promptbox is running. On Wayland,
  some setups lose it when the app quits unless you run a clipboard manager.
- Wayland doesn't let apps choose their own window position, so your
  compositor decides where it opens.

## License

MIT

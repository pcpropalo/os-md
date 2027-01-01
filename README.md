## os-md.py — markdown editor with live preview

> Status **Alpha** (v26.12-alpha). Interfaces and CLI flags may change.

#### Demo
![screenshot](demo/os-md.png)

#### Run
```shell
cd /tmp
curl -O https://raw.githubusercontent.com/pcpropalo/os-md/main/os-md.py
chmod +x os-md.py
./os-md.py
```
#### Dependencies

Not all of them are in your distribution's base set; install the missing
ones separately:

Required:

- `python-gobject`, `gtk3`, `gtksourceview4`

#### Usage / Options

```
Usage:
  os-md.py [FILE.md ...]    open files in tabs of a single window
  os-md.py render FILE.md   render plain text to stdout
  os-md.py --help           show this help
```

#### Desktop integration

To launch from the menu, save the text below as
`~/.local/share/applications/os-md.desktop` and replace
**`/absolute/path/to/...`** with the real full path — `~` and relative
paths are not expanded in `Exec`. If the entry does not appear, log out
and back in.

```ini
[Desktop Entry]
Type=Application
Name=os-md
Comment=Markdown editor
Exec=/absolute/path/to/os-md.py %f
Icon=accessories-text-editor
Terminal=false
Categories=Utility;TextEditor;
MimeType=text/markdown;text/x-markdown;text/plain;
```

#### Configuration

Tunable constants live in the `tunable parameters` section at the top of
the script; edit values in place.

Window size, split ratio, font size, last directory, and line-number
visibility are saved automatically to `os-md_config.json` next to the
script.

#### License
MIT — see [LICENSE](LICENSE).

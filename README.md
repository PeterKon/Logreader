# Logreader

Logreader is a Windows desktop application for finding errors and other text patterns in log files. Matches are highlighted along with the surrounding lines to provide context.

![Logreader showing highlighted matches and surrounding lines in a Consul log](assets/logreader-screenshot.png)

## Download

[Download the latest release](https://github.com/PeterKon/logreader/releases/latest) for Windows x64.

Extract the ZIP and run **Logreader.exe**. No installation or Python environment is required.

## Features

- Built-in patterns for common errors, network, application, database and system issues.
- Custom text and regex patterns with case matching and exclusion options.
- Configurable context around matches.
- Search and navigation between results and the original log.
- Multiple files in separate tabs.
- Bookmarks with notes.
- Saved filter profiles and sessions.

Supports UTF-8, UTF-16 and UTF-32 with BOM, and Windows-1252 as fallback.

## Run from source

Requires Python 3.10 or newer.

```powershell
git clone https://github.com/PeterKon/logreader.git
cd logreader
python -B tools/setup_environment.py
.\.local\venv\Scripts\Activate.ps1
logreader
```

Run `logreader -p` to display analysis and rendering times.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## License

GNU General Public License v3.0. See [LICENSE](LICENSE).

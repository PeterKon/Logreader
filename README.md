# Logreader

Logreader is a Windows desktop application for finding errors and other text patterns in log files. Matches are highlighted along with the surrounding lines to provide context.

Logreader ships with **Courier Logline**, our custom-built font that serves as the application’s default. Derived from Courier Prime and distributed under the same SIL Open Font License 1.1, it was designed to improve readability and clarity when analyzing dense log files.

![Courier Logline at 9 pt showing a failed health check and recovery with highlighted matches](assets/courier-logline-9pt.png)

![Logreader showing highlighted matches and surrounding lines in a Consul log](assets/logreader-screenshot.png)

## Download

[Download the latest release](https://github.com/PeterKon/Logreader/releases/latest) for Windows x64.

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
git clone https://github.com/PeterKon/Logreader.git
cd Logreader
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

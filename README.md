<h1 align="center">Logreader</h1>

Logreader is a Windows desktop application for finding errors and other text patterns in log files. Matches are highlighted along with the surrounding lines to provide context.

Logreader ships with **Courier Logline**, our custom-built font that serves as the application’s default. Derived from Courier Prime and distributed under the same SIL Open Font License 1.1, it was designed to improve readability and clarity when analyzing dense log files.

<p align="center">
  <img src="assets/courier-logline-9pt.png" alt="Courier Logline at 9 pt showing a failed health check and recovery with highlighted matches">
</p>

![Logreader showing highlighted matches and surrounding lines in a Consul log](assets/logreader-screenshot.png)

## Download

[Download the latest release](https://github.com/PeterKon/Logreader/releases/latest) for Windows x64.

Extract the ZIP and run **Logreader.exe**. No installation or Python environment is required.

Report bugs or request features through [GitHub Issues](https://github.com/PeterKon/Logreader/issues).

## Features

- Built-in patterns for common errors, network, application, database and system issues.
- Custom text and regex patterns with case matching and exclusion options.
- Configurable context around matches.
- Search and navigation between results and the original log.
- Multiple files in separate tabs.
- Bookmarks with notes.
- Saved filter profiles and sessions.

Supports UTF-8 with or without a BOM, and UTF-16 and UTF-32 with a BOM. Windows-1252 is used as a fallback.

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

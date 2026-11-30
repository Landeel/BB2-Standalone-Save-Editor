# Builds the standalone BB2Editor.exe into dist\ (needs Python 3 and: pip install pyinstaller)
python -m PyInstaller --noconfirm --onefile --windowed --name BB2Editor `
    --distpath dist --workpath build --specpath build --paths src src\app.py

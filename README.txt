Offline PC Part Picker & Steam Game Checker
===========================================

Prerequisites:
1. Python 3.10+ (https://www.python.org/downloads/ - on Windows, tick "Add Python to PATH")
2. Git (https://git-scm.com/downloads - needed to sync the open-source parts database)

How to Run:
- Windows: Double-click "run_windows.bat"
- Linux:   Run "chmod +x run_linux.sh && ./run_linux.sh" in a terminal

First launch will take ~1 minute to download the hardware database and Steam Top 100.
After that, everything runs offline and auto-updates once every 30 days.


This is my first vibe coaded thing ive uploaded, im sure i have made mistakes so be kind,

i wanted to add this below too for the windows app

Extract the zip first: They need to right-click the downloaded zip and select Extract All... before opening PC-Part-Picker.exe (running it from inside the zip preview will fail).

Windows SmartScreen: The first time they open it, Windows may show a "Windows protected your PC" popup—just click More info > Run anyway.

Database sync: Steam Game Checker works out of the box, while PC Part Picker needs Git for Windows installed if they want to auto-sync the open-source parts database.

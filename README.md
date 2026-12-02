<p align="center"><img src="docs/logo.png" width="160" alt="Basecamp One logo"></p>

# Basecamp One Alpha

Basecamp One turns a rough terrain sculpt into detailed terrain on your own Windows PC.

## Before you start

> [!IMPORTANT]
> - **Windows 10 or 11, 64-bit.** Other systems are not supported.
> - **Microsoft Edge or Google Chrome.** The app opens in its own Edge or Chrome window. Edge is part of Windows,
>   so usually nothing needs to be installed.
> - **About 1 GB of free disk space.**
> - **A DirectX 12 graphics card** makes terrain generation considerably faster. On a laptop, plug in the charger:
>   on battery, Windows slows the graphics card down.

## Install

### 1. Open PowerShell

Open **Windows PowerShell** from the Start menu.

> [!WARNING]
> Open it normally, **not** with **Run as administrator**. No step needs administrator rights.

<!-- screenshot: docs/images/1-open-powershell.png (Start menu with PowerShell highlighted) -->

### 2. Install Git and Python

```powershell
winget install -e --id Git.Git; winget install -e --id Python.Python.3.10 --architecture x64
```

Click **Yes** if Windows asks for permission. Wait until the `>` prompt comes back.

> [!IMPORTANT]
> **Close PowerShell now.** Git and Python only work in a PowerShell window opened after they were installed.

<!-- screenshot: docs/images/2-install-tools.png (PowerShell after both installs finished) -->

### 3. Download Basecamp One

Open a **new** PowerShell window (as in step 1), then paste:

```powershell
cd ([Environment]::GetFolderPath('Desktop')); git clone https://github.com/Basecamp-One/BasecampOne-Desktop.git; cd BasecampOne-Desktop; py -3.10-64 setup_alpha.py; explorer .
```

This puts a **BasecampOne-Desktop** folder on your desktop and installs Basecamp One in it. Setup shows its three
steps and the download progress; it takes a few minutes. When it prints **Ready**, the folder opens.

<!-- screenshot: docs/images/3-ready.png (PowerShell showing Ready, folder opening) -->

### 4. Start it

Double-click **Start Basecamp One** in that folder.

For a shortcut on your desktop, double-click **Create desktop shortcut** in the same folder once.

<!-- screenshot: docs/images/4-folder.png (the folder, Start Basecamp One highlighted) -->
<!-- screenshot: docs/images/5-app.png (the app window) -->

## Update

Updates bring new features and fixes. Your library and settings are kept.

1. Close Basecamp One.
2. Double-click **Update Basecamp One** in the **BasecampOne-Desktop** folder (on your desktop, unless you moved it).
3. When the window says **Basecamp One is up to date**, press any key and start the app as usual.

## If something goes wrong

- **"git is not recognized" or "py is not recognized":** close PowerShell, open a new window and repeat the step. If it
  still fails, repeat step 2.
- **"Permission denied" when downloading:** close PowerShell, open it normally (not as administrator)
  and repeat step 3.
- **The download stopped halfway:** double-click **Start Basecamp One**. It finishes the installation before starting.
- **Terrain generation is slow on a laptop:** plug in the charger.
- **The app window doesn't open:** open File Explorer, paste `%LOCALAPPDATA%\BasecampOne` into the address bar and press
  **Enter**. Send **runner.log** from that folder to the person helping you.

Taking part in the research is optional. The consent screen in the app explains what each run shares and how to withdraw.

## License

See [LICENSE.txt](LICENSE.txt): free to use, share and modify, also for commercial work; the app and the model may
not be sold. Terrain you generate is yours. Third-party components keep their own licenses
([site/THIRD-PARTY-NOTICES.txt](site/THIRD-PARTY-NOTICES.txt)).

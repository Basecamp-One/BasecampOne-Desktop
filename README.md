<p align="center"><img src="docs/logo.png" width="160" alt="Basecamp One logo"></p>

# Basecamp One Alpha

Basecamp One turns a rough terrain sculpt into detailed terrain on your own Windows PC.

**You need:** Windows 10 or 11 (64-bit), Edge or Chrome, and about 1 GB of free disk space. A DirectX 12 graphics card makes it faster.

## Install

### 1. Open PowerShell

Open **Windows PowerShell** from the Start menu.

<!-- screenshot: docs/images/1-open-powershell.png (Start menu with PowerShell highlighted) -->

### 2. Install Git and Python

```powershell
winget install -e --id Git.Git; winget install -e --id Python.Python.3.10 --architecture x64
```

Click **Yes** if Windows asks for permission. When the `>` prompt comes back, **close PowerShell** so Windows picks up the new tools.

<!-- screenshot: docs/images/2-install-tools.png (PowerShell after both installs finished) -->

### 3. Download Basecamp One

Open PowerShell again (step 1), then paste:

```powershell
git clone https://github.com/Basecamp-One/BasecampOne-Desktop.git; cd BasecampOne-Desktop; py -3.10-64 setup_alpha.py; explorer .
```

This takes a few minutes. When it prints **Ready**, the Basecamp One folder opens.

<!-- screenshot: docs/images/3-ready.png (PowerShell showing Ready, folder opening) -->

### 4. Start it

Double-click **Start Basecamp One** in that folder.

To get a desktop shortcut, right-click **Start Basecamp One** and choose **Send to > Desktop (create shortcut)**. On Windows 11, choose **Show more options** first.

<!-- screenshot: docs/images/4-folder.png (the folder, Start Basecamp One highlighted) -->
<!-- screenshot: docs/images/5-app.png (the app window) -->

## Update

Updates bring new features and fixes. Your library and settings are kept.

1. Close Basecamp One.
2. Double-click **Update Basecamp One** in the Basecamp One folder. To find the folder from your desktop shortcut, right-click the shortcut and choose **Open file location**.
3. When the window says **Basecamp One is up to date**, press any key and start the app as usual.

## If something goes wrong

- **"git is not recognized" or "py is not recognized":** close PowerShell, open it again and repeat the step. If it still fails, repeat step 2.
- **The download stopped halfway:** double-click **Start Basecamp One**. It finishes the installation before starting.
- **The app window doesn't open:** open File Explorer, paste `%LOCALAPPDATA%\BasecampOne` into the address bar and press **Enter**. Send **runner.log** from that folder to the person helping you.

Taking part in the research is optional. The consent screen in the app explains what each run shares and how to withdraw.

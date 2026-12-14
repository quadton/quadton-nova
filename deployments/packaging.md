# Packaging notes

## Windows

`scripts/build_windows.ps1` builds a PyInstaller onedir bundle. Onedir is preferred to
onefile: it starts faster and antivirus tools treat it better. Add an icon with
`--icon assets/nova.ico` once an icon exists.

For an installer, wrap `dist/QUADTON NOVA` with Inno Setup or WiX:

```
[Setup]
AppName=QUADTON NOVA
AppVersion=0.1.0
DefaultDirName={autopf}\QUADTON NOVA
OutputBaseFilename=quadton-nova-setup
[Files]
Source: "dist\QUADTON NOVA\*"; DestDir: "{app}"; Flags: recursesubdirs
[Icons]
Name: "{autoprograms}\QUADTON NOVA"; Filename: "{app}\QUADTON NOVA.exe"
```

## Linux

`scripts/build_linux.sh` builds a PyInstaller bundle. For an AppImage, use
[appimagetool](https://github.com/AppImage/appimagetool):

```
mkdir -p AppDir/usr/bin
cp -r dist/quadton-nova/* AppDir/usr/bin/
cat > AppDir/quadton-nova.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=QUADTON NOVA
Exec=quadton-nova
Icon=quadton-nova
Categories=Utility;Development;
DESKTOP
appimagetool AppDir QUADTON-NOVA-x86_64.AppImage
```

## Verification checklist

A package is not release-ready until, on a real machine:

1. The window opens with the dark theme and the sidebar.
2. `nova doctor` (or the packaged equivalent) reports providers and capabilities.
3. The local API answers on `127.0.0.1:8765`.
4. A chat round trip works with a configured provider.
5. A read-only tool runs; a write tool asks for approval.
6. File paths resolve correctly for the packaged working directory.

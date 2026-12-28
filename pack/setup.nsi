; One installer, no administrator rights, nothing else to download.
Unicode true
!include MUI2.nsh
!include x64.nsh
!include FileFunc.nsh
Name "Matinee"
OutFile "/dist/MatineeSetup.exe"
InstallDir "$LOCALAPPDATA\Programs\Matinee"
RequestExecutionLevel user
; One block per file: a single solid block would pass the 2 GB limit
SetCompressor zlib
!define MUI_ICON "stage/matinee.ico"
!define MUI_UNICON "stage/matinee.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Matinee.exe"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Matinee"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Matinee"
VIAddVersionKey "FileDescription" "Matinee installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "MIT licence"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Matinee needs 64-bit Windows 10 or 11."
    Abort
  ${EndIf}
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  ; An older version's files must not mix with the new ones. Only folders Matinee itself made are cleared.
  IfFileExists "$INSTDIR\uninstall.exe" 0 +7
    RMDir /r "$INSTDIR\matinee"
    RMDir /r "$INSTDIR\lib"
    RMDir /r "$INSTDIR\python"
    RMDir /r "$INSTDIR\ffmpeg"
    RMDir /r "$INSTDIR\runtime"
    RMDir /r "$INSTDIR\models"
  File /r "stage/*"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Matinee.lnk" "$INSTDIR\Matinee.exe"
  CreateShortcut "$DESKTOP\Matinee.lnk" "$INSTDIR\Matinee.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Matinee"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\Matinee.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  RMDir /r "$INSTDIR\matinee"
  RMDir /r "$INSTDIR\lib"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\ffmpeg"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\models"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\Matinee.exe"
  Delete "$INSTDIR\matinee.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Matinee.lnk"
  Delete "$DESKTOP\Matinee.lnk"
  DeleteRegKey HKCU "${KEY}"
  MessageBox MB_YESNO|MB_DEFBUTTON2 "Also delete Matinee's working files, choices and saved keys? Your films and the ones you made are not touched." /SD IDNO IDNO +2
    RMDir /r "$LOCALAPPDATA\Matinee"
SectionEnd

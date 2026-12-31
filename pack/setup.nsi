; One installer, no administrator rights, nothing else to download.
; This part holds only Python and Matinee.exe. Everything else is packed after the end of it (pack.py) and Python takes it out (unpack.py).
Unicode true
!include MUI2.nsh
!include x64.nsh
!include FileFunc.nsh
!include LogicLib.nsh
Name "Matinee"
OutFile "/dist/MatineeSetup.exe"
InstallDir "$LOCALAPPDATA\Programs\Matinee"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Matinee" "DisplayIcon"   ; where an older version is
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
!define MUI_ICON "stage/matinee.ico"
!define MUI_UNICON "stage/matinee.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Matinee.exe"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Matinee"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckFolder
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

; Another program's folder must never be mixed with Matinee's: updating and removing clear folders by name
Function CheckFolder
  ${DirState} "$INSTDIR" $0
  ${If} $0 == 1
  ${AndIfNot} ${FileExists} "$INSTDIR\python\pythonw.exe"
    MessageBox MB_ICONEXCLAMATION "There are other files in this folder. Please choose a new or empty one, for example:$\n$INSTDIR\Matinee"
    Abort
  ${EndIf}
FunctionEnd

; Windows can't replace files that are in use
!macro CLOSED un
Function ${un}Closed
  again:
  FindWindow $0 "MatineeWindow"
  ${If} $0 <> 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Matinee is open. Please close it, then choose Retry." /SD IDCANCEL IDRETRY again
    Abort
  ${EndIf}
  ; Its hidden half can outlive the window, and the first version had no window of its own
  ClearErrors
  ${If} ${FileExists} "$INSTDIR\python\pythonw.exe"
    ${For} $1 1 50   ; up to 25 seconds to finish by itself: it needed 18 after a scan was stopped on a slow computer
      ClearErrors
      Delete "$INSTDIR\python\pythonw.exe"
      ${IfNot} ${Errors}
        ${ExitFor}
      ${EndIf}
      Sleep 500
    ${Next}
    ${If} ${FileExists} "$INSTDIR\python\pythonw.exe"
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Matinee is still working in the background. Please close it, wait a moment, then choose Retry." /SD IDCANCEL IDRETRY again
      Abort
    ${EndIf}
  ${EndIf}
FunctionEnd
!macroend
!insertmacro CLOSED ""
!insertmacro CLOSED "un."

!macro CLEAR
  RMDir /r "$INSTDIR\matinee"
  RMDir /r "$INSTDIR\lib"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\ffmpeg"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\models"
  RMDir /r "$INSTDIR\licenses"
!macroend

Section
  AddSize ${SIZE}
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\python"
  File /r "stage/python/*"
  File "unpack.py"
  SetOutPath "$PLUGINSDIR"
  DetailPrint "Checking the download..."
  nsExec::ExecToLog '"$PLUGINSDIR\python\python.exe" -X utf8 "$PLUGINSDIR\python\unpack.py" check "$EXEPATH"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "This installer is damaged or not complete. Please download it again. Nothing was changed." /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  ; An older version's files must not mix with the new ones. Only folders Matinee itself made are cleared.
  Call Closed
  ${If} ${FileExists} "$INSTDIR\uninstall.exe"
    !insertmacro CLEAR
  ${EndIf}
  SetOutPath "$INSTDIR\python"
  File /r "stage/python/*"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  DetailPrint "Unpacking. This takes a minute or two..."
  nsExec::ExecToLog '"$PLUGINSDIR\python\python.exe" -X utf8 "$PLUGINSDIR\python\unpack.py" "$EXEPATH" "$INSTDIR"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Matinee couldn't be installed. Is there enough free space (2.5 GB), and is every Matinee window closed? Then please run this installer again." /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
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
  Call un.Closed
  !insertmacro CLEAR
  Delete "$INSTDIR\Matinee.exe"
  Delete "$INSTDIR\WebView2Loader.dll"
  Delete "$INSTDIR\matinee.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Matinee.lnk"
  Delete "$DESKTOP\Matinee.lnk"
  DeleteRegKey HKCU "${KEY}"
  MessageBox MB_YESNO|MB_DEFBUTTON2 "Also delete Matinee's working files, choices and saved keys? Your films and the ones you made are not touched." /SD IDNO IDNO +2
    RMDir /r "$LOCALAPPDATA\Matinee"
SectionEnd

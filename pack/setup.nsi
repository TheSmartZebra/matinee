; One installer, no administrator rights, nothing else to download.
; This part holds only Python and Matinee.exe. Everything else is packed after the end of it (pack.py) and Python takes it out (unpack.py).
Unicode true
!include MUI2.nsh
!include x64.nsh
!include FileFunc.nsh
!include LogicLib.nsh
Name "Matinee"
Var UPDATE   ; 1: Matinee itself started this (/UPDATE). Then nothing is asked, and it opens again at the end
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
; Asked once; an update goes on in the same language
!define MUI_LANGDLL_REGISTRY_ROOT "HKCU"
!define MUI_LANGDLL_REGISTRY_KEY "${KEY}"
!define MUI_LANGDLL_REGISTRY_VALUENAME "Language"
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipInUpdate
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckFolder
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipInUpdate
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Spanish"
!insertmacro MUI_LANGUAGE "French"
!insertmacro MUI_RESERVEFILE_LANGDLL
!macro SAY name en es fr
  LangString ${name} ${LANG_ENGLISH} "${en}"
  LangString ${name} ${LANG_SPANISH} "${es}"
  LangString ${name} ${LANG_FRENCH} "${fr}"
!macroend
!insertmacro SAY BITS "Matinee needs 64-bit Windows 10 or 11." "Matinee necesita Windows 10 u 11 de 64 bits." "Matinee a besoin de Windows 10 ou 11 en 64 bits."
!insertmacro SAY OTHERS "There are other files in this folder. Please choose a new or empty one, for example:" "Hay otros archivos en esta carpeta. Elige una nueva o vacía, por ejemplo:" "Ce dossier contient d’autres fichiers. Choisissez-en un nouveau ou vide, par exemple :"
!insertmacro SAY ISOPEN "Matinee is open. Please close it, then choose Retry." "Matinee está abierto. Ciérralo y elige Reintentar." "Matinee est ouvert. Fermez-le, puis choisissez Réessayer."
!insertmacro SAY WORKING "Matinee is still working in the background. Please close it, wait a moment, then choose Retry." "Matinee sigue trabajando en segundo plano. Ciérralo, espera un momento y elige Reintentar." "Matinee travaille encore en arrière-plan. Fermez-le, attendez un instant, puis choisissez Réessayer."
!insertmacro SAY CHECKING "Checking the download..." "Comprobando la descarga..." "Vérification du téléchargement..."
!insertmacro SAY DAMAGED "This installer is damaged or not complete. Please download it again. Nothing was changed." "Este instalador está dañado o incompleto. Descárgalo de nuevo. No se ha cambiado nada." "Ce programme d’installation est endommagé ou incomplet. Téléchargez-le à nouveau. Rien n’a été modifié."
!insertmacro SAY UNPACKING "Unpacking. This takes a minute or two..." "Descomprimiendo. Tarda uno o dos minutos..." "Décompression. Cela prend une minute ou deux..."
!insertmacro SAY FAILED "Matinee couldn't be installed. Is there enough free space (2.5 GB), and is every Matinee window closed? Then please run this installer again." "No se pudo instalar Matinee. ¿Hay suficiente espacio libre (2,5 GB) y están cerradas todas las ventanas de Matinee? Vuelve a ejecutar este instalador." "Matinee n’a pas pu être installé. Y a-t-il assez d’espace libre (2,5 Go) et toutes les fenêtres de Matinee sont-elles fermées ? Relancez ensuite ce programme."
!insertmacro SAY ALSODATA "Also delete Matinee's working files, choices and saved keys? Your films and the ones you made are not touched." "¿Borrar también los archivos de trabajo, las elecciones y las claves guardadas de Matinee? Tus películas y las que hiciste no se tocan." "Supprimer aussi les fichiers de travail, les choix et les clés enregistrées de Matinee ? Vos films et ceux que vous avez créés ne sont pas touchés."
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Matinee"
VIAddVersionKey "FileDescription" "Matinee installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "MIT licence"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "$(BITS)"
    Abort
  ${EndIf}
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/UPDATE" $1
  ${IfNot} ${Errors}
    StrCpy $UPDATE 1
  ${EndIf}
  ReadRegStr $0 HKCU "${KEY}" "Language"
  ${If} $UPDATE != 1
  ${OrIf} $0 != ""
    !insertmacro MUI_LANGDLL_DISPLAY
  ${EndIf}
FunctionEnd
Function SkipInUpdate
  ${If} $UPDATE == 1
    Abort
  ${EndIf}
FunctionEnd
Function .onInstSuccess
  ${If} $UPDATE == 1
    Exec '"$INSTDIR\Matinee.exe"'
  ${EndIf}
FunctionEnd
Function .onInstFailed
  ${If} $UPDATE == 1
  ${AndIf} ${FileExists} "$INSTDIR\Matinee.exe"
    Exec '"$INSTDIR\Matinee.exe"'
  ${EndIf}
FunctionEnd
Function un.onInit
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd

; Another program's folder must never be mixed with Matinee's: updating and removing clear folders by name
Function CheckFolder
  ${DirState} "$INSTDIR" $0
  ${If} $0 == 1
  ${AndIfNot} ${FileExists} "$INSTDIR\python\pythonw.exe"
    MessageBox MB_ICONEXCLAMATION "$(OTHERS)$\n$INSTDIR\Matinee"
    Abort
  ${EndIf}
FunctionEnd

; Windows can't replace files that are in use
!macro CLOSED un
Function ${un}Closed
  ${If} $UPDATE == 1   ; Matinee is just closing
    ${For} $1 1 60
      FindWindow $0 "MatineeWindow"
      ${If} $0 == 0
        ${ExitFor}
      ${EndIf}
      Sleep 500
    ${Next}
  ${EndIf}
  again:
  FindWindow $0 "MatineeWindow"
  ${If} $0 <> 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(ISOPEN)" /SD IDCANCEL IDRETRY again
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
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(WORKING)" /SD IDCANCEL IDRETRY again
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
  DetailPrint "$(CHECKING)"
  nsExec::ExecToLog '"$PLUGINSDIR\python\python.exe" -X utf8 "$PLUGINSDIR\python\unpack.py" check "$EXEPATH"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "$(DAMAGED)" /SD IDOK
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
  DetailPrint "$(UNPACKING)"
  nsExec::ExecToLog '"$PLUGINSDIR\python\python.exe" -X utf8 "$PLUGINSDIR\python\unpack.py" "$EXEPATH" "$INSTDIR"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "$(FAILED)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  ; The window speaks this language until another one is chosen in Settings
  ${IfNot} ${Silent}
  ${AndIf} $UPDATE != 1
    StrCpy $0 "en"
    ${If} $LANGUAGE == ${LANG_SPANISH}
      StrCpy $0 "es"
    ${ElseIf} $LANGUAGE == ${LANG_FRENCH}
      StrCpy $0 "fr"
    ${EndIf}
    FileOpen $1 "$INSTDIR\language.txt" w
    FileWrite $1 $0
    FileClose $1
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
  Delete "$INSTDIR\language.txt"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Matinee.lnk"
  Delete "$DESKTOP\Matinee.lnk"
  DeleteRegKey HKCU "${KEY}"
  MessageBox MB_YESNO|MB_DEFBUTTON2 "$(ALSODATA)" /SD IDNO IDNO +2
    RMDir /r "$LOCALAPPDATA\Matinee"
SectionEnd

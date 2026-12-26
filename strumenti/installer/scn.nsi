; SCN - (5.34) installer per Windows. Lo compila strumenti/crea_installer.py, che prepara la confezione in PAYLOAD.
;   makensis -DVERSIONE=5.34 -DPAYLOAD=... -DUSCITA=... [-DLIGHT] scn.nsi        (NSIS 3.09, Windows o Linux)
; In silenzio:  SCN_setup.exe /S            opzioni: /RIAPRI  /D=C:\cartella        SCN_setup.exe /S su una copia che c'e' = aggiorna
; Senza permessi di amministratore: SCN va in %LOCALAPPDATA%\Programs\SCN, con la stessa disposizione dello zip (cosi' gli
; aggiornamenti dentro SCN funzionano come sempre), e le foto nella cartella personale. Cambia sul computer: la sua cartella, i
; collegamenti, HKCU\Software\SCN, la voce in "App installate". Firewall, servizi e Microsoft Defender non si toccano.
Unicode true
!addincludedir "${__FILEDIR__}"
!include LogicLib.nsh
!include nsDialogs.nsh
!include WinMessages.nsh
!include WinVer.nsh
!include x64.nsh
!include FileFunc.nsh
!include WordFunc.nsh
!define PY_URL "https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
!define PY_SHA 1f2ab53880fc67ea323398c6388e05af28addc99a8e389209f08a51fdff4b149
!ifdef VELOCE                                   ; solo per le prove: si compila in pochi secondi
  SetCompressor zlib
!else
  SetCompressor /SOLID lzma
  SetCompressorDictSize 64
!endif
Name "SCN"
OutFile "${USCITA}"
InstallDir "$LOCALAPPDATA\Programs\SCN"
RequestExecutionLevel user
ManifestDPIAware true
ManifestSupportedOS all
XPStyle on
BrandingText " "
ShowInstDetails nevershow
AutoCloseWindow true
ShowUninstDetails nevershow
Icon "..\..\scn.ico"
UninstallIcon "..\..\scn.ico"
VIProductVersion "${VERSIONE}.0.0"
VIAddVersionKey ProductName "SCN"
VIAddVersionKey CompanyName "Critical Hit Club"
VIAddVersionKey FileDescription "SCN - film & photo scanner - setup"
VIAddVersionKey FileVersion "${VERSIONE}"
VIAddVersionKey ProductVersion "${VERSIONE}"
VIAddVersionKey LegalCopyright "Critical Hit Club"

!define SFONDO DEDCD6
!define NERO 141413
!define GRIGIO 5F5D57
!define ROSSO E63329
!define CHIAVE "SOFTWARE\SCN"
!define DISINST "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\SCN"

Var Arte
Var Titolo
Var Bmp
Var F1
Var F2
Var FT
Var Dpi
Var Desk
Var Apri
Var Riapri
Var Archivio          ; vuoto = la cartella personale di chi usa SCN
Var hDir
Var hArc
Var hArcB
Var hR1
Var hR2
Var hDesk
Var hApri
Var Dati
Var Prima
Var Riusa
Var EraAperto

!include "testi.nsh"

; ------------------------------------------------------------------ aspetto
!macro PX out v
  IntOp ${out} ${v} * $Dpi
  IntOp ${out} ${out} / 96
!macroend
!define PX "!insertmacro PX"

!macro SPOSTA h x y w a
  ${PX} $R1 ${x}
  ${PX} $R2 ${y}
  ${PX} $R3 ${w}
  ${PX} $R4 ${a}
  System::Call 'user32::MoveWindow(p ${h}, i $R1, i $R2, i $R3, i $R4, i 1)'
!macroend

!macro FINESTRA un
Function ${un}Finestra
  ; una finestra di 720x440 punti: a sinistra l'immagine, a destra la pagina, sotto i tasti
  System::Call 'user32::GetDC(p 0) p .r0'
  System::Call 'gdi32::GetDeviceCaps(p r0, i 88) i .r1'
  System::Call 'user32::ReleaseDC(p 0, p r0)'
  StrCpy $Dpi $1
  ${If} $Dpi < 96
    StrCpy $Dpi 96
  ${EndIf}
  CreateFont $FT "Segoe UI Semibold" 17 400
  CreateFont $F1 "Segoe UI" 9 400
  CreateFont $F2 "Segoe UI" 8 400
  ; quanto occupano bordi e titolo
  System::Call '*(i,i,i,i) p .r9'
  ${PX} $R3 720
  ${PX} $R4 440
  System::Call '*$9(i 0, i 0, i $R3, i $R4)'
  System::Call 'user32::GetWindowLong(p $HWNDPARENT, i -16) i .r2'
  System::Call 'user32::GetWindowLong(p $HWNDPARENT, i -20) i .r3'
  System::Call 'user32::AdjustWindowRectEx(p r9, i r2, i 0, i r3)'
  System::Call '*$9(i .r4, i .r5, i .r6, i .r7)'
  System::Free $9
  IntOp $6 $6 - $4
  IntOp $7 $7 - $5
  System::Call 'user32::GetSystemMetrics(i 0) i .r4'
  System::Call 'user32::GetSystemMetrics(i 1) i .r5'
  IntOp $4 $4 - $6
  IntOp $4 $4 / 2
  IntOp $5 $5 - $7
  IntOp $5 $5 / 2
  System::Call 'user32::MoveWindow(p $HWNDPARENT, i r4, i r5, i r6, i r7, i 1)'
  SetCtlColors $HWNDPARENT ${NERO} ${SFONDO}
  ; via le righe e le scritte di serie
  !insertmacro SENZA_SCRITTE $HWNDPARENT
  GetDlgItem $0 $HWNDPARENT 1018
  !insertmacro SPOSTA $0 278 84 418 290
  GetDlgItem $0 $HWNDPARENT 1
  !insertmacro SPOSTA $0 586 394 110 30
  SendMessage $0 ${WM_SETFONT} $F1 1
  GetDlgItem $0 $HWNDPARENT 3
  !insertmacro SPOSTA $0 468 394 110 30
  SendMessage $0 ${WM_SETFONT} $F1 1
  GetDlgItem $0 $HWNDPARENT 2
  !insertmacro SPOSTA $0 278 394 110 30
  SendMessage $0 ${WM_SETFONT} $F1 1
  ; l'immagine: la misura piu' vicina allo zoom di Windows
  InitPluginsDir
  SetOutPath $PLUGINSDIR
  ${If} $Dpi <= 96
    File /oname=arte.bmp "arte_100.bmp"
  ${ElseIf} $Dpi <= 120
    File /oname=arte.bmp "arte_125.bmp"
  ${ElseIf} $Dpi <= 144
    File /oname=arte.bmp "arte_150.bmp"
  ${Else}
    File /oname=arte.bmp "arte_200.bmp"
  ${EndIf}
  ${PX} $R3 250
  ${PX} $R4 440
  System::Call 'user32::CreateWindowEx(i 0, t "STATIC", t "", i 0x5000000E, i 0, i 0, i $R3, i $R4, p $HWNDPARENT, p 0, p 0, p 0) p .s'
  Pop $Arte
  System::Call 'user32::LoadImage(p 0, t "$PLUGINSDIR\arte.bmp", i 0, i $R3, i $R4, i 0x10) p .s'
  Pop $Bmp
  SendMessage $Arte 0x172 0 $Bmp
  ${PX} $R1 278
  ${PX} $R2 26
  ${PX} $R3 418
  ${PX} $R4 40
  System::Call 'user32::CreateWindowEx(i 0, t "STATIC", t "", i 0x50000080, i $R1, i $R2, i $R3, i $R4, p $HWNDPARENT, p 0, p 0, p 0) p .s'
  Pop $Titolo
  SetCtlColors $Titolo ${NERO} ${SFONDO}
  SendMessage $Titolo ${WM_SETFONT} $FT 1
FunctionEnd
!macroend
; via tutte le scritte, le righe e le icone di serie di quella finestra
!macro SENZA_SCRITTE h
  StrCpy $R9 0
  ${Do}
    FindWindow $R9 "Static" "" ${h} $R9
    ${If} $R9 = 0
      ${Break}
    ${EndIf}
    ShowWindow $R9 ${SW_HIDE}
  ${Loop}
!macroend
!insertmacro FINESTRA ""
!insertmacro FINESTRA "un."

!macro TITOLO t
  SendMessage $Titolo ${WM_SETTEXT} 0 "STR:${t}"
  System::Call 'user32::InvalidateRect(p $Titolo, p 0, i 1)'
!macroend

!macro PAGINA
  nsDialogs::Create 1018
  Pop $0
  SetCtlColors $0 ${NERO} ${SFONDO}
!macroend
; un controllo coi colori di SCN: tipo x y larghezza altezza testo -> variabile (punti, seguono lo zoom)
!macro COSA tipo x y w a testo out
  ${PX} $R1 ${x}
  ${PX} $R2 ${y}
  ${PX} $R3 ${w}
  ${PX} $R4 ${a}
  ${NSD_Create${tipo}} $R1 $R2 $R3 $R4 "${testo}"
  Pop ${out}
  SendMessage ${out} ${WM_SETFONT} $F1 1
  !if "${tipo}" != "DirRequest"
  !if "${tipo}" != "Button"
    SetCtlColors ${out} ${NERO} ${SFONDO}
  !endif
  !endif
!macroend
!macro FINE_INST un
Function ${un}InstVista
  FindWindow $0 "#32770" "" $HWNDPARENT
  SetCtlColors $0 ${NERO} ${SFONDO}
  GetDlgItem $1 $0 1027
  ShowWindow $1 ${SW_HIDE}
  GetDlgItem $1 $0 1016
  ShowWindow $1 ${SW_HIDE}
  !insertmacro SENZA_SCRITTE $0
  GetDlgItem $1 $0 1006
  ShowWindow $1 ${SW_SHOW}
  !insertmacro SPOSTA $1 0 6 418 22
  SetCtlColors $1 ${GRIGIO} ${SFONDO}
  SendMessage $1 ${WM_SETFONT} $F1 1
  GetDlgItem $1 $0 1004
  !insertmacro SPOSTA $1 0 34 418 14
  System::Call 'uxtheme::SetWindowTheme(p r1, w " ", w " ")'
  SendMessage $1 0x409 0 0x2933E6        ; PBM_SETBARCOLOR: rosso SCN
  SendMessage $1 0x2001 0 0xCAC8C2       ; PBM_SETBKCOLOR
FunctionEnd
!macroend
!insertmacro FINE_INST ""
!insertmacro FINE_INST "un."

; ------------------------------------------------------------------ pagine
Page custom pBenvenuto pBenvenutoFine
Page custom pOpzioni pOpzioniFine
Page instfiles "" InstVista
Page custom pFine pFineVia
UninstPage custom un.pTogli un.pTogliFine
UninstPage instfiles "" un.InstVista
UninstPage custom un.pFine
Function .onGUIInit
  Call Finestra
FunctionEnd
Function un.onGUIInit
  Call un.Finestra
FunctionEnd

Function pBenvenuto
  ${If} $Prima == ""
    !insertmacro TITOLO "$(tInstalla)"
  ${Else}
    !insertmacro TITOLO "$(tAggiorna)"
  ${EndIf}
  !insertmacro PAGINA
  !insertmacro COSA Label 0 0 418 78 "$(benvenuto)" $1
  !ifdef LIGHT
    !insertmacro COSA Label 0 92 418 66 "$(leggero)" $1
  !else
    !insertmacro COSA Label 0 92 418 66 "$(completo)" $1
  !endif
  SetCtlColors $1 ${GRIGIO} ${SFONDO}
  ${If} $Prima != ""                          ; aggiornamento: stesse cartelle e stesse scelte di prima
    GetDlgItem $0 $HWNDPARENT 1
    SendMessage $0 ${WM_SETTEXT} 0 "STR:$(bAggiorna)"
    !insertmacro COSA Label 0 172 418 40 "$(oProgramma): $INSTDIR" $1
    SetCtlColors $1 ${GRIGIO} ${SFONDO}
  ${EndIf}
  !insertmacro COSA Label 0 252 418 34 "SCN ${VERSIONE} · $(licenza)" $1
  SetCtlColors $1 ${GRIGIO} ${SFONDO}
  SendMessage $1 ${WM_SETFONT} $F2 1
  nsDialogs::Show
FunctionEnd

Function pBenvenutoFine
  ${If} $Prima != ""
    Call chiedoDiChiudere
  ${EndIf}
FunctionEnd

; SCN e' aperto? Si chiede il permesso di chiuderlo; no = si resta sulla pagina. Chiuso da qui, alla fine si riapre da solo
!macro AIUTO py comando
  nsExec::ExecToStack '"${py}" -I -B "$PLUGINSDIR\aiuto.py" ${comando}'
  Pop $0
  Pop $1
!macroend
Function chiedoDiChiudere
  ${If} ${FileExists} "$INSTDIR\programma\python\python.exe"
    !insertmacro AIUTO "$INSTDIR\programma\python\python.exe" 'aperto "$INSTDIR"'
    ${If} $0 == 11
      MessageBox MB_ICONEXCLAMATION "$(eAperto)"
      Abort
    ${EndIf}
    ${If} $0 == 10
      MessageBox MB_ICONQUESTION|MB_YESNO "$(cChiudo)" IDYES +2
      Abort
      StrCpy $EraAperto 1
    ${EndIf}
  ${EndIf}
FunctionEnd

Function pOpzioni
  ${If} $Prima != ""
    Abort
  ${EndIf}
  !insertmacro TITOLO "$(tOpzioni)"
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$(bInstalla)"
  !insertmacro PAGINA
  !insertmacro COSA Label 0 0 418 18 "$(oProgramma)" $1
  !insertmacro COSA DirRequest 0 20 322 24 "$INSTDIR" $hDir
  !insertmacro COSA Button 330 19 88 26 "$(bSfoglia)" $1
  ${NSD_OnClick} $1 sfogliaDir
  !insertmacro COSA Label 0 58 418 18 "$(oFoto)" $1
  !insertmacro COSA RadioButton 0 78 418 20 "$(oFotoMia)" $hR1
  !insertmacro COSA RadioButton 0 100 418 20 "$(oFotoAltra)" $hR2
  !insertmacro COSA DirRequest 18 122 304 24 "$Archivio" $hArc
  !insertmacro COSA Button 330 121 88 26 "$(bSfoglia)" $hArcB
  ${NSD_OnClick} $hArcB sfogliaArc
  ${NSD_OnClick} $hR1 cambiaArc
  ${NSD_OnClick} $hR2 cambiaArc
  ${If} $Archivio == ""
    ${NSD_Check} $hR1
  ${Else}
    ${NSD_Check} $hR2
  ${EndIf}
  !insertmacro COSA CheckBox 0 164 418 20 "$(oDesk)" $hDesk
  ${NSD_SetState} $hDesk $Desk
  Push $0
  Call cambiaArc
  nsDialogs::Show
FunctionEnd

Function cambiaArc
  Pop $0
  ${NSD_GetState} $hR2 $0
  EnableWindow $hArc $0
  EnableWindow $hArcB $0
FunctionEnd
Function sfogliaDir
  Pop $0
  ${NSD_GetText} $hDir $1
  nsDialogs::SelectFolderDialog "$(oProgramma)" "$1"
  Pop $0
  ${If} $0 != error
    StrCpy $1 $0 "" -4
    ${If} $1 != "\SCN"
      StrCpy $1 $0 1 -1
      ${If} $1 == "\"
        StrCpy $0 "$0SCN"
      ${Else}
        StrCpy $0 "$0\SCN"
      ${EndIf}
    ${EndIf}
    ${NSD_SetText} $hDir $0
  ${EndIf}
FunctionEnd
Function sfogliaArc
  Pop $0
  nsDialogs::SelectFolderDialog "$(oFoto)" ""
  Pop $0
  ${If} $0 != error
    ${NSD_SetText} $hArc $0
  ${EndIf}
FunctionEnd

Function pOpzioniFine
  ${NSD_GetText} $hDir $INSTDIR
  ${NSD_GetState} $hDesk $Desk
  ${NSD_GetState} $hR2 $0
  StrCpy $Archivio ""
  ${If} $0 == ${BST_CHECKED}
    ${NSD_GetText} $hArc $Archivio
    StrCpy $1 $Archivio 1 1
    StrCpy $2 $Archivio 2
    ${If} $1 != ":"
    ${AndIf} $2 != "\\"
      MessageBox MB_ICONEXCLAMATION "$(eFoto)"
      Abort
    ${EndIf}
  ${EndIf}
  Call controllaDir
  Pop $0
  ${If} $0 != ""
    MessageBox MB_ICONEXCLAMATION "$0"
    Abort
  ${EndIf}
  Call chiedoDiChiudere
FunctionEnd

; la cartella va bene? "" oppure il motivo. Mai dentro una cartella con roba d'altri
Function controllaDir
  StrCpy $1 $INSTDIR 1 1
  ${If} $1 != ":"
    Push "$(eDir)"
    Return
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\programma\server.py"      ; anche una copia presa dallo zip: diventa installata, con le sue foto
  ${AndIfNot} ${FileExists} "$INSTDIR\programma\.installato"
  ${AndIfNot} ${FileExists} "$INSTDIR\.prima\server.py"
    FindFirst $1 $2 "$INSTDIR\*.*"
    ${DoWhile} $2 != ""
      ${If} $2 != "."
      ${AndIf} $2 != ".."
      ${AndIf} $2 != ".nuovo"
        FindClose $1
        Push "$(ePiena)"
        Return
      ${EndIf}
      FindNext $1 $2
    ${Loop}
    FindClose $1
  ${EndIf}
  Push ""
FunctionEnd

Function pFine
  !insertmacro TITOLO "$(tFatto)"
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$(bFine)"
  GetDlgItem $0 $HWNDPARENT 3
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 2
  ShowWindow $0 ${SW_HIDE}
  !insertmacro PAGINA
  !insertmacro COSA Label 0 0 418 90 "$(fatto)" $1
  ${If} $EraAperto == 1                       ; era aperto: si e' gia' riaperto da solo
    StrCpy $Apri 0
  ${Else}
    StrCpy $Apri 1
    !insertmacro COSA CheckBox 0 104 418 22 "$(oApri)" $hApri
    ${NSD_Check} $hApri
  ${EndIf}
  nsDialogs::Show
FunctionEnd
Function pFineVia
  ${If} $Apri == 1
    ${NSD_GetState} $hApri $Apri
  ${EndIf}
  ${If} $Apri == ${BST_CHECKED}
    Call apriScn
  ${EndIf}
FunctionEnd
Function apriScn
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\SCN.exe"'
FunctionEnd

; ------------------------------------------------------------------ partenza
; una sola alla volta: due installazioni insieme, o una sopra una rimozione non ancora finita (che Windows lascia andare in sottofondo), si
; cancellerebbero i file a vicenda. In silenzio si aspetta il proprio turno, fino a 5 minuti (codice 8); con la finestra lo si dice
!macro UNO_SOLO
  System::Call 'kernel32::CreateMutex(p 0, i 0, t "Local\SCN_installazione") p .R8'
  ${Do}
    ${If} ${Silent}
      System::Call 'kernel32::WaitForSingleObject(p R8, i 300000) i .R9'
    ${Else}
      System::Call 'kernel32::WaitForSingleObject(p R8, i 3000) i .R9'
    ${EndIf}
    ${If} $R9 != 258                              ; 258 = occupato. Libero, o chi lo teneva e' finito: tocca a noi, fino alla chiusura
      ${Break}
    ${EndIf}
    ${If} ${Silent}
      SetErrorLevel 8
      Quit
    ${EndIf}
    ${If} ${Cmd} `MessageBox MB_ICONEXCLAMATION|MB_RETRYCANCEL "$(eUnaSola)" IDCANCEL`
      SetErrorLevel 8
      Quit
    ${EndIf}
  ${Loop}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "$(e64)" /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
  ${If} ${IsNativeARM64}                       ; PC ARM: SCN e' x64, e solo Windows 11 lo fa andare
    ReadRegStr $0 HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion" CurrentBuildNumber
    ${If} $0 < 22000
      MessageBox MB_ICONSTOP "$(eArm)" /SD IDOK
      SetErrorLevel 3
      Quit
    ${EndIf}
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "$(eWin)" /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
  !insertmacro UNO_SOLO
  SetRegView 64
  SetShellVarContext current
  ReadRegStr $0 HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion" CurrentBuildNumber
  ${If} $0 < 17763
    MessageBox MB_ICONEXCLAMATION|MB_OKCANCEL "$(eBuild)" /SD IDOK IDOK +3
    SetErrorLevel 3
    Quit
  ${EndIf}
  StrCpy $Desk 1
  InitPluginsDir
  File /oname=$PLUGINSDIR\aiuto.py "aiuto.py"
  ReadRegStr $0 HKCU "${CHIAVE}" Cartella
  ${If} $0 != ""
  ${AndIf} ${FileExists} "$0\programma\server.py"
  ${AndIf} $INSTDIR == "$LOCALAPPDATA\Programs\SCN"        ; non e' stata chiesta un'altra cartella con /D
    StrCpy $INSTDIR $0
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\programma\server.py"
    StrCpy $Prima $INSTDIR
    ReadRegDWORD $Desk HKCU "${CHIAVE}" Desktop
    ${If} ${Errors}
      StrCpy $Desk 1
    ${EndIf}
  ${EndIf}
  ${GetParameters} $1
  ClearErrors
  ${GetOptions} $1 "/RIAPRI" $2
  ${IfNot} ${Errors}
    StrCpy $Riapri 1
  ${EndIf}
  ${If} ${Silent}
    Call controllaDir
    Pop $0
    ${If} $0 != ""
      SetErrorLevel 4
      Quit
    ${EndIf}
  ${EndIf}
FunctionEnd

; ------------------------------------------------------------------ installazione
; la cartella del programma si scambia tutta insieme: se SCN e' aperto il cambio non riesce, e resta quella di prima
!macro CHIUDI_SCN
  StrCpy $0 0
  ${If} ${FileExists} "$INSTDIR\programma\python\python.exe"
    SetOutPath $TEMP
    !insertmacro AIUTO "$INSTDIR\programma\python\python.exe" 'chiudi "$INSTDIR"'
  ${EndIf}
!macroend

!ifdef LIGHT
; il Python di SCN: quello della versione di prima, o una copia di quello del computer, o scaricato. In cima alla pila "ok" o il motivo
!define PYQUI "$INSTDIR\.nuovo\python"
!define PYFARE "$PLUGINSDIR\python_leggero.py"

; $R0 = una cartella con python.exe: se va bene resta in $R5
Function provaPython
  ${If} $R5 == ""
  ${AndIf} $R0 != ""
  ${AndIf} ${FileExists} "$R0\python.exe"
    nsExec::Exec '"$R0\python.exe" -I -B "${PYFARE}" va'
    Pop $0
    ${If} $0 == 0
      StrCpy $R5 $R0
    ${EndIf}
  ${EndIf}
FunctionEnd
!macro CERCA radice versione
  ReadRegStr $R0 ${radice} "SOFTWARE\Python\PythonCore\${versione}\InstallPath" ""
  Call provaPython
!macroend
Function pythonLeggero
  ${If} ${FileExists} "$INSTDIR\programma\python\.scn_librerie"
    nsExec::Exec '"$INSTDIR\programma\python\python.exe" -I -B "${PYFARE}" pronto "$INSTDIR\programma\python"'
    Pop $0
    ${If} $0 == 0
      StrCpy $Riusa 1
      Push ok
      Return
    ${EndIf}
  ${EndIf}
  SetDetailsPrint textonly
  DetailPrint "$(dPython)"
  SetDetailsPrint listonly
  StrCpy $R5 ""
  !insertmacro CERCA HKLM 3.12
  !insertmacro CERCA HKCU 3.12
  !insertmacro CERCA HKLM 3.13
  !insertmacro CERCA HKCU 3.13
  !insertmacro CERCA HKLM 3.14
  !insertmacro CERCA HKCU 3.14
  ${If} $R5 == ""                                           ; non c'e': lo stesso Python del pacchetto completo
    StrCpy $R6 "$WINDIR\Sysnative"                          ; l'installer e' a 32 bit: i programmi di Windows veri stanno qui
    ${IfNot} ${FileExists} "$R6\curl.exe"
      StrCpy $R6 $SYSDIR
    ${EndIf}
    SetDetailsPrint textonly
    DetailPrint "$(dScaricoPython)"
    SetDetailsPrint listonly
    nsExec::ExecToStack '"$R6\curl.exe" -sS -L --fail --proto =https --retry 3 -o "$PLUGINSDIR\python.tar.gz" "${PY_URL}"'
    Pop $0
    Pop $1
    ${If} $0 != 0
      Push "python: $1 ($0)"
      Return
    ${EndIf}
    nsExec::ExecToStack '"$R6\certutil.exe" -hashfile "$PLUGINSDIR\python.tar.gz" SHA256'
    Pop $0
    Pop $1
    ${WordFind} "$1" "${PY_SHA}" "E+1{" $2
    ${If} ${Errors}
      ClearErrors
      Push "python: SHA-256"
      Return
    ${EndIf}
    nsExec::ExecToStack '"$R6\tar.exe" -xzf "$PLUGINSDIR\python.tar.gz" -C "$INSTDIR\.nuovo"'
    Pop $0
    Pop $1
    Delete "$PLUGINSDIR\python.tar.gz"
    StrCpy $R5 "${PYQUI}"
    ${IfNot} ${FileExists} "$R5\python.exe"
      Push "python: $1"
      Return
    ${EndIf}
  ${EndIf}
  !insertmacro TITOLO "$(tLibrerie)"
  SetDetailsPrint textonly
  nsExec::ExecToLog '"$R5\python.exe" -I -B "${PYFARE}" prepara "${PYQUI}"'
  Pop $0
  SetDetailsPrint listonly
  !insertmacro TITOLO "$(tInCorso)"
  ${If} $0 == 0
    Push ok
  ${Else}
    Push "pip: $0"
  ${EndIf}
FunctionEnd
!endif

Section "SCN"
  SetRegView 64
  SetShellVarContext current
  SetDetailsPrint textonly
  !insertmacro TITOLO "$(tInCorso)"
  DetailPrint "$(dCopio)"
  SetDetailsPrint listonly
  RMDir /r "$INSTDIR\.nuovo"
  ${If} ${FileExists} "$INSTDIR\.prima\*.*"                 ; un'installazione interrotta: si riparte da quella buona
    ${If} ${FileExists} "$INSTDIR\programma\server.py"
      RMDir /r "$INSTDIR\.prima"
    ${Else}
      RMDir /r "$INSTDIR\programma"
      Rename "$INSTDIR\.prima" "$INSTDIR\programma"
    ${EndIf}
  ${EndIf}
  ClearErrors
  SetOverwrite on
  SetOutPath "$INSTDIR\.nuovo"
  File /r "${PAYLOAD}\programma\*.*"
  ${If} ${Errors}
    SetOutPath $TEMP
    RMDir /r "$INSTDIR\.nuovo"
    MessageBox MB_ICONSTOP "$(eScrivi)" /SD IDOK
    SetErrorLevel 5
    Abort
  ${EndIf}
  StrCpy $Riusa 0
  !ifdef LIGHT
    SetOutPath $PLUGINSDIR
    File "python_leggero.py"
    File "librerie.txt"
    File /nonfatal /r "${PAYLOAD}\python_inclusi"
    SetOutPath $TEMP
    Call pythonLeggero
    Pop $0
    ${If} $0 != "ok"
      SetOutPath $TEMP
      RMDir /r "$INSTDIR\.nuovo"
      RMDir "$INSTDIR"
      MessageBox MB_ICONSTOP "$(eRete)$\r$\n$\r$\n$0" /SD IDOK
      SetErrorLevel 7
      Abort
    ${EndIf}
  !endif
  StrCpy $4 "$INSTDIR\.nuovo\python\python.exe"
  ${If} $Riusa == 1
    StrCpy $4 "$INSTDIR\programma\python\python.exe"
  ${EndIf}
  !insertmacro AIUTO "$4" 'elenco "$INSTDIR"'
  ${If} $0 != 0
    SetOutPath $TEMP
    RMDir /r "$INSTDIR\.nuovo"
    MessageBox MB_ICONSTOP "$(eScrivi)$\r$\n$\r$\n$1" /SD IDOK
    SetErrorLevel 5
    Abort
  ${EndIf}

  SetDetailsPrint textonly
  DetailPrint "$(dChiudo)"
  SetDetailsPrint listonly
  ${If} ${FileExists} "$INSTDIR\programma\*.*"
    FileOpen $0 "$INSTDIR\programma\.in_corso" w
    FileClose $0
    !insertmacro CHIUDI_SCN
    !insertmacro AIUTO "$4" 'riporta "$INSTDIR"'               ; impostazioni e modelli di chi usa SCN
    ${If} $0 != 0
      Delete "$INSTDIR\programma\.in_corso"
      RMDir /r "$INSTDIR\.nuovo"
      MessageBox MB_ICONSTOP "$(eScrivi)$\r$\n$\r$\n$1" /SD IDOK
      SetErrorLevel 5
      Abort
    ${EndIf}
    SetOutPath $TEMP
    StrCpy $3 0
    riprova:
    ClearErrors
    Rename "$INSTDIR\programma" "$INSTDIR\.prima"
    ${If} ${Errors}
      IntOp $3 $3 + 1
      Sleep 500
      ${If} ${Silent}
        IntCmp $3 60 0 riprova
      ${Else}
        IntCmp $3 20 0 riprova
        StrCpy $3 0
        MessageBox MB_ICONEXCLAMATION|MB_RETRYCANCEL "$(eAperto)" IDCANCEL lascia
        !insertmacro CHIUDI_SCN
        Goto riprova
        lascia:
      ${EndIf}
      Delete "$INSTDIR\programma\.in_corso"
      RMDir /r "$INSTDIR\.nuovo"
      SetErrorLevel 6
      Abort
    ${EndIf}
  ${EndIf}
  SetOutPath $TEMP
  ClearErrors
  ${If} $Riusa == 1                                         ; leggero: il Python di prima ha gia' le librerie giuste
    Rename "$INSTDIR\.prima\python" "$INSTDIR\.nuovo\python"
  ${EndIf}
  ${IfNot} ${Errors}
    Rename "$INSTDIR\.nuovo" "$INSTDIR\programma"
  ${EndIf}
  ${If} ${Errors}
    ${If} $Riusa == 1
      Rename "$INSTDIR\.nuovo\python" "$INSTDIR\.prima\python"
    ${EndIf}
    Rename "$INSTDIR\.prima" "$INSTDIR\programma"
    Delete "$INSTDIR\programma\.in_corso"
    RMDir /r "$INSTDIR\.nuovo"
    MessageBox MB_ICONSTOP "$(eScrivi)" /SD IDOK
    SetErrorLevel 5
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  File "${PAYLOAD}\SCN.exe"
  File "${PAYLOAD}\LEGGIMI - README.txt"
  WriteUninstaller "$INSTDIR\Uninstall SCN.exe"
  RMDir /r /REBOOTOK "$INSTDIR\.prima"
  SetRebootFlag false
  Delete "$INSTDIR\programma\.in_corso"
  ${If} $Archivio == ""
    StrCpy $Archivio "$PROFILE\SCN"
  ${EndIf}
  !insertmacro AIUTO "$INSTDIR\programma\python\python.exe" 'archivio "$INSTDIR" "$Archivio"'

  SetDetailsPrint textonly
  DetailPrint "$(dFinisco)"
  SetDetailsPrint listonly
  WriteRegStr HKCU "${CHIAVE}" Cartella "$INSTDIR"
  WriteRegStr HKCU "${CHIAVE}" Versione "${VERSIONE}"
  WriteRegDWORD HKCU "${CHIAVE}" Desktop $Desk
  WriteRegStr HKCU "${DISINST}" DisplayName "SCN"
  WriteRegStr HKCU "${DISINST}" DisplayVersion "${VERSIONE}"
  WriteRegStr HKCU "${DISINST}" Publisher "Critical Hit Club"
  WriteRegStr HKCU "${DISINST}" DisplayIcon "$INSTDIR\SCN.exe"
  WriteRegStr HKCU "${DISINST}" InstallLocation "$INSTDIR"
  WriteRegStr HKCU "${DISINST}" UninstallString '"$INSTDIR\Uninstall SCN.exe"'
  WriteRegStr HKCU "${DISINST}" QuietUninstallString '"$INSTDIR\Uninstall SCN.exe" /S'
  WriteRegStr HKCU "${DISINST}" URLInfoAbout "https://github.com/criticalhitclub/SCN"
  WriteRegDWORD HKCU "${DISINST}" NoModify 1
  WriteRegDWORD HKCU "${DISINST}" NoRepair 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${DISINST}" EstimatedSize $0
  CreateShortcut "$SMPROGRAMS\SCN.lnk" "$INSTDIR\SCN.exe" "" "$INSTDIR\SCN.exe" 0 SW_SHOWNORMAL "" "SCN - film & photo scanner"
  ${If} $Desk == 1
    CreateShortcut "$DESKTOP\SCN.lnk" "$INSTDIR\SCN.exe" "" "$INSTDIR\SCN.exe" 0 SW_SHOWNORMAL "" "SCN - film & photo scanner"
  ${Else}
    Delete "$DESKTOP\SCN.lnk"
  ${EndIf}
  ${If} $Riapri == 1
  ${OrIf} $EraAperto == 1
    Call apriScn
  ${EndIf}
SectionEnd

Function .onInstFailed
  ${If} ${Silent}
  ${AndIf} $Riapri == 1
  ${AndIf} ${FileExists} "$INSTDIR\SCN.exe"
    Call apriScn
  ${EndIf}
FunctionEnd

; ------------------------------------------------------------------ disinstallazione
Function un.onInit
  !insertmacro UNO_SOLO
  SetRegView 64
  SetShellVarContext current
  StrCpy $Dati 1
  InitPluginsDir
  File /oname=$PLUGINSDIR\aiuto.py "aiuto.py"
  ${GetParameters} $1
  ClearErrors
  ${GetOptions} $1 "/TIENI" $2                ; /S /TIENI: restano impostazioni e modelli scaricati
  ${IfNot} ${Errors}
    StrCpy $Dati 0
  ${EndIf}
  ${IfNot} ${FileExists} "$INSTDIR\programma\server.py"
    MessageBox MB_ICONSTOP "$(eDir)" /SD IDOK
    Quit
  ${EndIf}
FunctionEnd

Function un.pTogli
  !insertmacro TITOLO "$(tTogli)"
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$(bTogli)"
  !insertmacro PAGINA
  !insertmacro COSA Label 0 0 418 112 "$(togli)" $1
  !insertmacro COSA CheckBox 0 122 418 22 "$(oDati)" $hApri
  ${NSD_SetState} $hApri $Dati
  !insertmacro COSA Label 18 146 400 40 "$(oDatiNota)" $1
  SetCtlColors $1 ${GRIGIO} ${SFONDO}
  SendMessage $1 ${WM_SETFONT} $F2 1
  nsDialogs::Show
FunctionEnd
Function un.pTogliFine
  ${NSD_GetState} $hApri $Dati
FunctionEnd
Function un.pFine
  !insertmacro TITOLO "$(tTolto)"
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$(bFine)"
  GetDlgItem $0 $HWNDPARENT 2
  ShowWindow $0 ${SW_HIDE}
  !insertmacro PAGINA
  !insertmacro COSA Label 0 0 418 112 "$(tolto)" $1
  nsDialogs::Show
FunctionEnd

Section "Uninstall"
  SetRegView 64
  SetShellVarContext current
  SetDetailsPrint textonly
  !insertmacro TITOLO "$(tTogli)"
  DetailPrint "$(dChiudo)"
  SetDetailsPrint listonly
  StrCpy $0 0
  !insertmacro CHIUDI_SCN
  ${If} $0 != 0                                 ; sta scansionando: non si toglie niente
    MessageBox MB_ICONEXCLAMATION "$(eScansiona)" /SD IDOK
    SetErrorLevel 6
    Abort
  ${EndIf}
  FileOpen $0 "$INSTDIR\programma\.in_corso" w
  FileClose $0
  SetOutPath $TEMP
  SetDetailsPrint textonly
  DetailPrint "$(dRimetto)"
  SetDetailsPrint listonly
  ; com'era Windows prima di SCN (originali.py), e il plug-in di Lightroom se c'e' (catalogo.py)
  SetOutPath "$INSTDIR\programma"
  nsExec::ExecToStack '"$INSTDIR\programma\python\python.exe" -B "$INSTDIR\programma\originali.py" --ripristina'
  Pop $0
  Pop $1
  nsExec::ExecToStack '"$INSTDIR\programma\python\python.exe" -B "$INSTDIR\programma\catalogo.py" --togli'
  Pop $0
  Pop $1
  SetOutPath $TEMP
  ${If} $Dati != 1                              ; restano impostazioni e modelli: via solo i file di SCN
    !insertmacro AIUTO "$INSTDIR\programma\python\python.exe" 'togli "$INSTDIR"'
    StrCpy $5 "$INSTDIR\programma\python"
  ${Else}
    StrCpy $5 "$INSTDIR\programma"
    Delete "$INSTDIR\cartella_archivio.txt"
  ${EndIf}
  Delete "$SMPROGRAMS\SCN.lnk"
  Delete "$DESKTOP\SCN.lnk"
  ${For} $3 1 15                                ; un antivirus puo' tenere aperto un file per qualche secondo
    RMDir /r "$5"
    ${IfNot} ${FileExists} "$5\*.*"
      ${Break}
    ${EndIf}
    Sleep 1000
  ${Next}
  ${If} ${FileExists} "$5\*.*"
    RMDir /r /REBOOTOK "$5"
  ${EndIf}
  RMDir /r /REBOOTOK "$INSTDIR\.prima"
  RMDir /r /REBOOTOK "$INSTDIR\.nuovo"
  RMDir /r "$INSTDIR\.aggiorna"
  Delete "$INSTDIR\SCN.exe"
  Delete "$INSTDIR\LEGGIMI - README.txt"
  Delete "$INSTDIR\Uninstall SCN.exe"
  RMDir "$INSTDIR"                              ; solo se e' vuota
  DeleteRegKey HKCU "${DISINST}"
  DeleteRegValue HKCU "${CHIAVE}" Cartella
  DeleteRegValue HKCU "${CHIAVE}" Versione
  DeleteRegValue HKCU "${CHIAVE}" Desktop
  DeleteRegKey /ifempty HKCU "${CHIAVE}"
SectionEnd

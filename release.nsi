Unicode true
RequestExecutionLevel user
SetCompressor zlib

!include "MUI2.nsh"
!include "x64.nsh"
!define REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\PpalliPpalli251"
!define DIR "$LOCALAPPDATA\Programs\PpalliPpalli251"
Name "빨리빨리 2.5.1 All-in-One Installer"
OutFile "build\PpalliPpalli-Setup-2.5.1-x64.exe"
InstallDir "${DIR}"
VIProductVersion "2.5.1.1"
VIAddVersionKey "ProductName" "빨리빨리"
VIAddVersionKey "FileDescription" "빨리빨리 Windows 설치 프로그램"
VIAddVersionKey "FileVersion" "2.5.1.1"
VIAddVersionKey "LegalCopyright" "PpalliPpalli"
!define MUI_ICON "app\Rabbit.ico"
!define MUI_UNICON "app\Rabbit.ico"
!if /FileExists "welcome.bmp"
!define MUI_WELCOMEFINISHPAGE_BITMAP "welcome.bmp"
!endif
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "빨리빨리 설치를 시작합니다"
!define MUI_WELCOMEPAGE_TEXT "현재 Windows 사용자 전용으로 메신저와 Python 실행 환경을 설치합니다.$\r$\n$\r$\n현재 Windows 계정에 접근할 수 있는 사람은 대화를 열 수 있습니다. v0.8.x 및 v0.9.x, 1.0의 대화와 설정을 공유합니다. 이전 버전을 트레이에서 완전히 종료하세요. 설치 과정에서 임시 키로 Windows 자격 증명 관리자와 암호화 기능을 점검합니다.$\r$\n$\r$\n설치 위치$\r$\n${DIR}"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION Launch
!define MUI_FINISHPAGE_RUN_TEXT "빨리빨리 실행"
!define MUI_FINISHPAGE_TEXT "시작 메뉴와 바탕 화면에 바로가기를 만들었습니다.$\r$\n$\r$\n바로가기를 열면 현재 Windows 계정으로 대화가 열립니다. 첫 실행 시 설치 및 진단에서 필요한 외부 도구를 선택하세요."
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "빨리빨리를 종료한 후 제거하세요. 개인 금고와 대화 기록, 기기 키 및 외부 AI 설정은 유지됩니다."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Korean"
Function .onInit
 SetShellVarContext current
 StrCpy $INSTDIR "${DIR}"
 ${IfNot} ${RunningX64}
  MessageBox MB_ICONSTOP "64비트 Windows가 필요합니다."
  Abort
 ${EndIf}
 IfFileExists "$INSTDIR\*.*" 0 +3
 MessageBox MB_ICONSTOP "설치 폴더가 이미 있습니다. 기존 설치본은 Windows 설정의 설치된 앱에서 먼저 제거하세요. 개인 금고는 유지됩니다."
 Abort
FunctionEnd
Function Launch
 SetOutPath "$INSTDIR"
 ExecShell "open" "$INSTDIR\PpalliPpalli.exe"
FunctionEnd
Function Cleanup
 !include "remove.nsh"
 SetOutPath "$TEMP"
 RMDir "$INSTDIR"
FunctionEnd
Section
 SetOutPath "$INSTDIR"
 SetOverwrite off
 StrCpy $0 "EXTRACT"
 ClearErrors
 File /r "app\*.*"
 IfErrors fail
 DetailPrint "실행 환경과 Windows 보안 저장소를 점검합니다."
 nsExec::ExecToLog /TIMEOUT=150000 '"$INSTDIR\runtime\python.exe" -B -E -s -X utf8 "$INSTDIR\desktop_check.py"'
 Pop $0
 StrCmp $0 "0" passed
 fail:
 Call Cleanup
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli250\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.5.0 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli250\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli243\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.4.3 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli243\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli242\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.4.2 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli242\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli241\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.4.1 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli241\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli240\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.4.0 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli240\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli232\PpalliPpalli.exe" 0 +3
 CreateShortcut "$DESKTOP\빨리빨리 2.3.2 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli232\PpalliPpalli.exe"
 Goto recovery_done
 IfFileExists "$LOCALAPPDATA\Programs\PpalliPpalli231\PpalliPpalli.exe" 0 +2
 CreateShortcut "$DESKTOP\빨리빨리 2.3.1 복구.lnk" "$LOCALAPPDATA\Programs\PpalliPpalli231\PpalliPpalli.exe"
 recovery_done:
 MessageBox MB_ICONSTOP "설치 점검 실패 ($0). 자세한 내용과 아래 로그를 확인하세요.$\r$\n$TEMP\PpalliPpalli-251-check.log"
 Abort
 passed:
 ClearErrors
 StrCpy $0 "UNINSTALLER"
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 IfErrors 0 +3
 Delete "$INSTDIR\Uninstall.exe"
 Goto fail
 CreateShortcut "$SMPROGRAMS\빨리빨리 2.5.1.lnk" "$INSTDIR\PpalliPpalli.exe" "" "$INSTDIR\Rabbit.ico" 0
 CreateShortcut "$SMPROGRAMS\빨리빨리 72시간 검사 2.5.1.lnk" "$INSTDIR\Run-72h.cmd"
 CreateShortcut "$SMPROGRAMS\빨리빨리 설정 2.5.1.lnk" "$INSTDIR\PpalliPpalli.exe" "--settings" "$INSTDIR\Rabbit.ico" 0
 CreateShortcut "$DESKTOP\빨리빨리 2.5.1.lnk" "$INSTDIR\PpalliPpalli.exe" "" "$INSTDIR\Rabbit.ico" 0
 WriteRegStr HKCU "${REG}" "DisplayIcon" "$INSTDIR\Rabbit.ico"
 WriteRegStr HKCU "${REG}" "DisplayName" "빨리빨리 2.5.1 All-in-One Installer"
 WriteRegStr HKCU "${REG}" "DisplayVersion" "2.5.1"
 WriteRegStr HKCU "${REG}" "InstallLocation" "$INSTDIR"
 WriteRegStr HKCU "${REG}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
 WriteRegDWORD HKCU "${REG}" "NoModify" 1
 WriteRegDWORD HKCU "${REG}" "NoRepair" 1
 IfErrors 0 +2
 MessageBox MB_ICONEXCLAMATION "바로가기 또는 앱 등록을 확인하세요. 설치 폴더에서 PpalliPpalli.exe로 실행할 수 있습니다."
SectionEnd
Section "Uninstall"
 SetShellVarContext current
 StrCpy $INSTDIR "${DIR}"
 Delete "$SMPROGRAMS\빨리빨리 2.5.1.lnk"
 Delete "$SMPROGRAMS\빨리빨리 72시간 검사 2.5.1.lnk"
 Delete "$SMPROGRAMS\빨리빨리 설정 2.5.1.lnk"
 Delete "$DESKTOP\빨리빨리 2.5.1.lnk"
 !include "remove.nsh"
 Delete "$INSTDIR\Uninstall.exe"
 DeleteRegKey HKCU "${REG}"
 RMDir "$INSTDIR"
SectionEnd

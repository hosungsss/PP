#include <windows.h>
#include <wchar.h>
static wchar_t base[32768],cmd[32768],py[32768];
int WINAPI WinMain(HINSTANCE x,HINSTANCE y,LPSTR args,int show){
 DWORD len=GetModuleFileNameW(NULL,base,32768);
 if(!len||len>32000)return 1;
 *wcsrchr(base,L'\\')=0;
 swprintf(py,32768,L"%ls\\runtime\\pythonw.exe",base);
 swprintf(cmd,32768,L"\"%ls\" -B -E -s -X utf8 \"%ls\\desktop.py\" %ls",py,base,strcmp(args,"--settings")==0?L"--settings":L"");
 STARTUPINFOW si={0};si.cb=sizeof(si);PROCESS_INFORMATION proc={0};
 if(!CreateProcessW(py,cmd,NULL,NULL,FALSE,0,NULL,base,&si,&proc)){MessageBoxW(NULL,L"Please reinstall PpalliPpalli.",L"PpalliPpalli",MB_ICONERROR);return 1;}
 CloseHandle(proc.hThread);CloseHandle(proc.hProcess);return 0;
}

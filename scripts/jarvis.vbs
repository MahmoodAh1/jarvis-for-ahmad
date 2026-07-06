' Jarvis launcher — the target of the desktop / Start Menu icon.
' Ensures the backend is running (starts it hidden if not), then opens the
' desktop window. All orchestration is invisible; only the app window shows.

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(scriptDir)
sh.CurrentDirectory = root

' Is the backend already listening on 127.0.0.1:8765?
check = "powershell -NoProfile -Command ""try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 8765); $c.Close(); exit 0 } catch { exit 1 }"""
If sh.Run(check, 0, True) <> 0 Then
    ' Not up — start it hidden and give it a moment to bind.
    sh.Run "wscript """ & scriptDir & "\backend.vbs""", 0, False
    WScript.Sleep 1500
End If

' Prefer the optimized release build; fall back to the debug build.
relExe = root & "\desktop\src-tauri\target\release\jarvis.exe"
dbgExe = root & "\desktop\src-tauri\target\debug\jarvis.exe"
If fso.FileExists(relExe) Then
    sh.Run """" & relExe & """", 1, False
ElseIf fso.FileExists(dbgExe) Then
    sh.Run """" & dbgExe & """", 1, False
Else
    ' No build yet — run the dev window (visible terminal).
    sh.Run "cmd /c cd /d """ & root & "\desktop"" && npm run tauri dev", 1, False
End If

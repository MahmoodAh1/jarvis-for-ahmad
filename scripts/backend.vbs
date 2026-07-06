' Starts the Jarvis Python backend with NO visible window.
' Used by the login auto-start entry and by the app launcher when the backend
' isn't already running. Window style 0 = fully hidden.

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' Project root = the parent of this script's folder.
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(scriptDir)

sh.CurrentDirectory = root
sh.Run "cmd /c uv run jarvis", 0, False

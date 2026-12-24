Dim sh, fso, baseDir, pyExe, launcher
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
pyExe = baseDir & "\runtime\python.exe"
launcher = baseDir & "\bootstrap\launcher.py"
If Not fso.FileExists(pyExe) Then
  pyExe = baseDir & "\.venv\Scripts\python.exe"
End If
If Not fso.FileExists(pyExe) Then
  pyExe = "python"
End If
sh.Run """" & pyExe & """ -X utf8 """ & launcher & """ --no-browser", 0, False

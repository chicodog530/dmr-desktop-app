Set WshShell = CreateObject("WScript.Shell")
strDesktop = WshShell.SpecialFolders("Desktop")
Set oShellLink = WshShell.CreateShortcut(strDesktop & "\DMR Transceiver.lnk")
oShellLink.TargetPath = WshShell.CurrentDirectory & "\run.bat"
oShellLink.WorkingDirectory = WshShell.CurrentDirectory
oShellLink.WindowStyle = 1
oShellLink.Description = "DMR Desktop Transceiver"
oShellLink.Save

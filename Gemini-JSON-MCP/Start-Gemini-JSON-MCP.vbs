Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")

root = "D:\Concat-AI\Gemini-JSON-MCP"
bat = root & "\Start-Gemini-JSON-MCP.bat"
url = "http://127.0.0.1:8010"

If Not FSO.FileExists(root & "\server.py") Then
    MsgBox "server.py tidak ditemukan!", 16, "Gemini-JSON-MCP"
    WScript.Quit
End If

WshShell.Run """" & bat & """", 0, False

For i = 1 To 30
    WScript.Sleep 1000

    On Error Resume Next
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 500, 500, 500, 500
    http.Open "GET", url & "/api/status", False
    http.Send

    If Err.Number = 0 Then
        If http.Status = 200 Then
            WshShell.Run url, 1, False
            WScript.Quit
        End If
    End If

    Err.Clear
    On Error GoTo 0
Next

MsgBox "Server belum merespons. Periksa proses Python.", 48, "Gemini-JSON-MCP"
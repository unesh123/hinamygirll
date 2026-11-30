import os
import win32process
import time

chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
target_url = "http://127.0.0.1:5200/"

si = win32process.STARTUPINFO()
si.lpDesktop = r"WinSta0\default"

cmd = f'"{chrome_path}" --new-window "{target_url}"'
print(f"Executing: {cmd} on desktop WinSta0\\default")

hProcess, hThread, dwProcessId, dwThreadId = win32process.CreateProcess(
    None, cmd, None, None, False, 0, None, None, si
)
print(f"Chrome launched on default desktop with PID: {dwProcessId}")

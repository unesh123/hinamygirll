import win32process

chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
temp_profile = r"C:\Users\unesh\AppData\Local\Temp\taskforge_chrome_profile"
target_url = "http://127.0.0.1:5200/"

si = win32process.STARTUPINFO()
si.lpDesktop = r"WinSta0\default"

cmd = f'"{chrome_path}" --user-data-dir="{temp_profile}" --new-window "{target_url}"'
print(f"Executing: {cmd} on desktop WinSta0\\default")

hProcess, hThread, dwProcessId, dwThreadId = win32process.CreateProcess(
    None, cmd, None, None, False, 0, None, None, si
)
print(f"Standalone Chrome launched on default desktop with PID: {dwProcessId}")

import win32process

edge_path = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
target_url = "http://127.0.0.1:5200/"

si = win32process.STARTUPINFO()
si.lpDesktop = r"WinSta0\default"

cmd = f'"{edge_path}" --new-window "{target_url}"'
print(f"Executing: {cmd} on desktop WinSta0\\default")

hProcess, hThread, dwProcessId, dwThreadId = win32process.CreateProcess(
    None, cmd, None, None, False, 0, None, None, si
)
print(f"Edge launched on default desktop with PID: {dwProcessId}")

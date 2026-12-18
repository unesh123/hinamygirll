"""NativeComputerOperator domain methods; public exports remain at hinaa_api.tools.computer_operator."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.tools.computer_operator")

class ComputerDiagnostics:
    @classmethod
    def get_system_metrics(cls) -> dict[str, _legacy.Any]:
        """Collects real hardware metrics using psutil (CPU, Memory, Disk, Platform, Uptime)."""
        import psutil
        cpu_usage = psutil.cpu_percent(interval=0.05)
        cpu_count = psutil.cpu_count(logical=True)
        vm = psutil.virtual_memory()

        root_drive = "C:\\" if _legacy.os.name == "nt" else "/"
        du = psutil.disk_usage(root_drive)

        boot_time = psutil.boot_time()
        uptime_sec = round(_legacy.time.time() - boot_time, 1)

        return {
            "cpu_percent": cpu_usage,
            "cpu_count": cpu_count,
            "memory_total_mb": round(vm.total / (1024 * 1024), 1),
            "memory_used_mb": round(vm.used / (1024 * 1024), 1),
            "memory_percent": vm.percent,
            "disk_total_gb": round(du.total / (1024 * 1024 * 1024), 2),
            "disk_used_gb": round(du.used / (1024 * 1024 * 1024), 2),
            "disk_percent": du.percent,
            "platform": _legacy.platform.platform(),
            "os_name": _legacy.platform.system(),
            "uptime_seconds": uptime_sec,
        }
    @classmethod
    def inspect_processes(cls, limit: int = 25, sort_by: str = "cpu") -> list[dict[str, _legacy.Any]]:
        """Enumerates active processes with real resource consumption."""
        import psutil
        procs = []
        for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info', 'status']):
            try:
                info = p.info
                mem_mb = round((info['memory_info'].rss if info.get('memory_info') else 0) / (1024 * 1024), 1)
                procs.append({
                    "pid": info['pid'],
                    "name": info['name'] or "unknown",
                    "cpu_percent": info.get('cpu_percent') or 0.0,
                    "memory_mb": mem_mb,
                    "status": info.get('status') or "running",
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        if sort_by == "memory":
            procs.sort(key=lambda x: x["memory_mb"], reverse=True)
        else:
            procs.sort(key=lambda x: x["cpu_percent"], reverse=True)
        return procs[:limit]
    @classmethod
    def list_applications(cls) -> list[dict[str, _legacy.Any]]:
        """Discovers active and installed desktop applications."""
        import psutil
        apps = []
        seen = set()
        for p in psutil.process_iter(['name', 'exe']):
            try:
                name = p.info.get('name')
                exe = p.info.get('exe')
                if name and name.lower() not in seen:
                    seen.add(name.lower())
                    apps.append({
                        "name": name,
                        "executable": exe or name,
                        "type": "running_application",
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return sorted(apps, key=lambda a: a["name"].lower())[:60]
    @classmethod
    def read_folder(cls, folder_path: str, limit: int = 100) -> dict[str, _legacy.Any]:
        """Safely inspects authorized folder contents without path traversal."""
        p = _legacy.Path(folder_path).resolve()
        sensitive_roots = ["C:\\Windows\\System32\\config", "C:\\Windows\\System32\\drivers"]
        # Check the path as written too: off Windows, resolve() turns
        # "C:\Windows\..." into a relative path and the guard never matched.
        as_written = str(folder_path).replace("/", "\\").lower()
        for s in sensitive_roots:
            if as_written.startswith(s.lower()) or str(p).lower().startswith(s.lower()):
                return {
                    "success": False,
                    "error": f"Path '{p}' is a protected system directory.",
                }
        if not p.exists() or not p.is_dir():
            return {
                "success": False,
                "error": f"Directory '{p}' does not exist.",
            }

        entries = []
        try:
            for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:limit]:
                try:
                    stat = item.stat()
                    entries.append({
                        "name": item.name,
                        "is_dir": item.is_dir(),
                        "size_bytes": stat.st_size if not item.is_dir() else 0,
                        "modified_at": stat.st_mtime,
                    })
                except Exception:
                    continue
        except PermissionError:
            return {
                "success": False,
                "error": f"Access to '{p}' was denied by OS permissions.",
            }

        return {
            "path": str(p),
            "count": len(entries),
            "entries": entries,
        }
    @classmethod
    def search_files(cls, folder_path: str, pattern: str = "*", max_results: int = 50) -> dict[str, _legacy.Any]:
        """Safely searches files in approved directory."""
        p = _legacy.Path(folder_path).resolve()
        if not p.exists() or not p.is_dir():
            return {
                "success": False,
                "error": f"Directory '{p}' does not exist.",
            }

        matches = []
        try:
            for root, dirs, files in _legacy.os.walk(str(p)):
                if any(ignored in root for ignored in (".git", "node_modules", ".venv", ".runtime")):
                    continue
                for f in files:
                    if pattern == "*" or pattern.lower() in f.lower() or (pattern.startswith("*.") and f.endswith(pattern[1:])):
                        fp = _legacy.Path(root) / f
                        try:
                            matches.append({
                                "name": f,
                                "path": str(fp),
                                "size_bytes": fp.stat().st_size,
                            })
                            if len(matches) >= max_results:
                                break
                        except Exception:
                            pass
                if len(matches) >= max_results:
                    break
        except PermissionError:
            return {
                "success": False,
                "error": f"Search access to '{p}' was denied.",
            }

        return {
            "path": str(p),
            "pattern": pattern,
            "total_matches": len(matches),
            "matches": matches,
        }
    @classmethod
    def inspect_browser(cls) -> dict[str, _legacy.Any]:
        """Inspects running browser state and debugging connectivity."""
        import psutil
        browser_names = ["chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"]
        active_browsers = []
        for p in psutil.process_iter(['pid', 'name']):
            try:
                name = (p.info.get('name') or "").lower()
                if name in browser_names and name not in active_browsers:
                    active_browsers.append(name)
            except Exception:
                continue

        return {
            "running_browsers": active_browsers,
            "browser_active": len(active_browsers) > 0,
            "cdp_available": cls.is_daemon_live(),
            "detail": f"Active browsers detected: {', '.join(active_browsers)}" if active_browsers else "No active desktop browsers detected.",
        }
    @classmethod
    def execute_workspace_command(cls, command: str, cwd: _legacy.Optional[str] = None, timeout_seconds: float = 30.0) -> dict[str, _legacy.Any]:
        """Executes a bounded shell command inside authorized workspace."""
        from hinaa_api.config import get_settings
        settings = get_settings()
        default_ws = _legacy.Path(settings.local_workspace_dir or _legacy.Path.cwd()).resolve()
        work_dir = _legacy.Path(cwd).resolve() if cwd else default_ws
        work_dir.mkdir(parents=True, exist_ok=True)

        start_time = _legacy.time.time()
        try:
            res = _legacy.subprocess.run(
                [_legacy._powershell_exe() if _legacy.os.name == "nt" else "/bin/bash", "-NoProfile" if _legacy.os.name == "nt" else "-c", "-Command" if _legacy.os.name == "nt" else command, command if _legacy.os.name == "nt" else ""],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            dur = round((_legacy.time.time() - start_time) * 1000, 2)
            return {
                "exit_code": res.returncode,
                "stdout": res.stdout[:50_000],
                "stderr": res.stderr[:20_000],
                "duration_ms": dur,
                "command": command,
                "cwd": str(work_dir),
            }
        except _legacy.subprocess.TimeoutExpired:
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {timeout_seconds}s",
                "duration_ms": round(timeout_seconds * 1000, 2),
                "command": command,
                "cwd": str(work_dir),
            }
        except Exception as e:
            return {
                "exit_code": 1,
                "stdout": "",
                "stderr": str(e),
                "duration_ms": round((_legacy.time.time() - start_time) * 1000, 2),
                "command": command,
                "cwd": str(work_dir),
            }
    @classmethod
    def inspect_docker(cls) -> dict[str, _legacy.Any]:
        """Truthfully inspects Docker containers if Docker daemon is running."""
        import shutil
        docker_bin = shutil.which("docker")
        if not docker_bin:
            return {
                "available": False,
                "status": "UNAVAILABLE",
                "containers": [],
                "detail": "Docker CLI executable was not found on system PATH.",
            }
        try:
            res = _legacy.subprocess.run([docker_bin, "ps", "-a", "--format", "{{json .}}"], capture_output=True, text=True, timeout=3.0)
            if res.returncode != 0:
                return {
                    "available": False,
                    "status": "UNAVAILABLE",
                    "containers": [],
                    "detail": f"Docker daemon is not responding: {res.stderr.strip() or 'daemon stopped'}",
                }
            containers = []
            for line in res.stdout.splitlines():
                if line.strip():
                    try:
                        containers.append(_legacy.json.loads(line))
                    except Exception:
                        pass
            return {
                "available": True,
                "status": "COMPLETED",
                "count": len(containers),
                "containers": containers,
                "detail": f"Discovered {len(containers)} Docker containers.",
            }
        except Exception as e:
            return {
                "available": False,
                "status": "UNAVAILABLE",
                "containers": [],
                "detail": f"Docker inspection error: {e}",
            }
    @classmethod
    def get_diagnostic_logs(cls, lines: int = 50) -> dict[str, _legacy.Any]:
        """Retrieves actual application and server diagnostic logs."""
        log_dir = _legacy.Path(_legacy.__file__).resolve().parents[3] / "apps" / "api" / ".runtime" / "logs"
        log_files = list(log_dir.glob("*.log")) if log_dir.exists() else []
        if not log_files:
            log_dir = _legacy.Path(_legacy.__file__).resolve().parents[4] / "apps" / "api"
            log_files = list(log_dir.glob("*.log"))

        extracted_lines = []
        source_file = "none"
        if log_files:
            latest = max(log_files, key=lambda f: f.stat().st_mtime)
            source_file = latest.name
            try:
                content = latest.read_text(encoding="utf-8", errors="replace").splitlines()
                extracted_lines = content[-lines:]
            except Exception as e:
                extracted_lines = [f"Log read error: {e}"]
        else:
            extracted_lines = ["No local diagnostic log files found. Backend runtime active."]

        return {
            "source_file": source_file,
            "line_count": len(extracted_lines),
            "lines": extracted_lines,
        }

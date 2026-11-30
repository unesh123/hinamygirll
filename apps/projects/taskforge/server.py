import http.server
import json
import os
import sys
import urllib.parse
import uuid
import datetime

PORT = 5200
DB_FILE = 'tasks_db.json'

def load_db():
    if not os.path.exists(DB_FILE):
        initial_data = {
            "projects": ["General", "Work", "Personal"],
            "tasks": [
                {
                    "id": "1",
                    "title": "Explore TaskForge Features",
                    "priority": "High",
                    "project": "General",
                    "completed": False,
                    "due_date": ""
                },
                {
                    "id": "2",
                    "title": "Create your first custom task",
                    "priority": "Medium",
                    "project": "General",
                    "completed": False,
                    "due_date": ""
                }
            ]
        }
        save_db(initial_data)
        return initial_data
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # Ensure every task has a due_date field
            for t in data.get("tasks", []):
                if "due_date" not in t:
                    t["due_date"] = ""
            return data
    except Exception:
        return {"projects": ["General"], "tasks": []}

def save_db(data):
    with open(DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)

def is_task_overdue(task):
    if task.get("completed"):
        return False
    due_date_str = task.get("due_date", "")
    if not due_date_str:
        return False
    try:
        due_date = datetime.date.fromisoformat(due_date_str)
        today = datetime.date.today()
        return due_date < today
    except Exception:
        return False

class TaskForgeHandler(http.server.SimpleHTTPRequestHandler):
    def _send_json(self, data, status=200):
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message, status=400):
        self._send_json({"error": message, "status": "error"}, status=status)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == '/health':
            return self._send_json({"status": "healthy", "version": "2.0.0", "tasks_count": len(load_db().get("tasks", []))})
        elif path == '/api/projects':
            db = load_db()
            return self._send_json(db.get("projects", []))
        elif path == '/api/tasks':
            db = load_db()
            tasks = db.get("tasks", [])

            # Filter by project
            if 'project' in query:
                proj = query['project'][0]
                if proj and proj != 'All':
                    tasks = [t for t in tasks if t.get('project') == proj]

            # Filter by priority
            if 'priority' in query:
                prio = query['priority'][0]
                if prio and prio != 'All':
                    tasks = [t for t in tasks if t.get('priority') == prio]

            # Filter by status (active, completed, overdue, all)
            if 'status' in query:
                status_filter = query['status'][0].lower()
                if status_filter == 'active':
                    tasks = [t for t in tasks if not t.get('completed')]
                elif status_filter == 'completed':
                    tasks = [t for t in tasks if t.get('completed')]
                elif status_filter == 'overdue':
                    tasks = [t for t in tasks if is_task_overdue(t)]

            # Filter by search string
            if 'search' in query:
                search_term = query['search'][0].strip().lower()
                if search_term:
                    tasks = [t for t in tasks if search_term in t.get('title', '').lower()]

            # Annotate overdue status
            annotated = []
            for t in tasks:
                t_copy = dict(t)
                t_copy["is_overdue"] = is_task_overdue(t)
                annotated.append(t_copy)

            return self._send_json(annotated)

        elif path in ('/api/export/csv', '/api/tasks/export'):
            # CSV Export Endpoint
            db = load_db()
            tasks = db.get("tasks", [])
            csv_lines = ["id,title,priority,project,completed,due_date,is_overdue"]
            for t in tasks:
                # Sanitize fields for CSV (RFC 4180 quotes)
                tid = t.get("id", "")
                title = '"' + t.get("title", "").replace('"', '""') + '"'
                priority = t.get("priority", "Medium")
                project = '"' + t.get("project", "General").replace('"', '""') + '"'
                completed = "true" if t.get("completed") else "false"
                due_date = t.get("due_date", "")
                overdue = "true" if is_task_overdue(t) else "false"
                csv_lines.append(f"{tid},{title},{priority},{project},{completed},{due_date},{overdue}")

            csv_data = "\r\n".join(csv_lines).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/csv; charset=utf-8')
            self.send_header('Content-Disposition', 'attachment; filename="taskforge_tasks.csv"')
            self.send_header('Content-Length', str(len(csv_data)))
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(csv_data)
            return

        else:
            return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get('Content-Length', 0))
        body_bytes = self.rfile.read(content_length)
        try:
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
        except Exception as e:
            return self._send_error_json(f"Malformed JSON: {e}", status=400)

        db = load_db()

        if path == '/api/projects':
            name = data.get('name', '').strip()
            if not name:
                return self._send_error_json("Project name cannot be empty", status=400)
            if name not in db.get('projects', []):
                db['projects'].append(name)
                save_db(db)
            return self._send_json(db['projects'])

        elif path == '/api/tasks':
            title = data.get("title", "").strip()
            if not title:
                return self._send_error_json("Task title cannot be empty", status=400)

            task_id = str(uuid.uuid4())[:8]
            new_task = {
                "id": task_id,
                "title": title,
                "priority": data.get("priority", "Medium"),
                "project": data.get("project", "General"),
                "due_date": data.get("due_date", "").strip(),
                "completed": False
            }
            db['tasks'].append(new_task)
            save_db(db)

            res = dict(new_task)
            res["is_overdue"] = is_task_overdue(new_task)
            return self._send_json(res, status=201)
        else:
            self._send_error_json("Endpoint not found", status=404)

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get('Content-Length', 0))
        body_bytes = self.rfile.read(content_length)
        try:
            data = json.loads(body_bytes.decode('utf-8')) if body_bytes else {}
        except Exception as e:
            return self._send_error_json(f"Malformed JSON: {e}", status=400)

        db = load_db()
        if path.startswith('/api/tasks'):
            task_id = data.get('id')
            if not task_id and len(path) > 11:
                task_id = path[11:].strip('/')

            if not task_id:
                return self._send_error_json("Task ID is required for update", status=400)

            for t in db['tasks']:
                if t['id'] == task_id:
                    if 'title' in data: t['title'] = data['title'].strip()
                    if 'priority' in data: t['priority'] = data['priority']
                    if 'project' in data: t['project'] = data['project']
                    if 'completed' in data: t['completed'] = bool(data['completed'])
                    if 'due_date' in data: t['due_date'] = data['due_date'].strip()
                    save_db(db)
                    res = dict(t)
                    res["is_overdue"] = is_task_overdue(t)
                    return self._send_json(res)
            return self._send_error_json("Task not found", status=404)
        else:
            self._send_error_json("Endpoint not found", status=404)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        db = load_db()
        if path.startswith('/api/tasks'):
            task_id = query.get('id', [None])[0]
            if not task_id and len(path) > 11:
                task_id = path[11:].strip('/')

            if task_id:
                initial_len = len(db['tasks'])
                db['tasks'] = [t for t in db['tasks'] if t['id'] != task_id]
                if len(db['tasks']) < initial_len:
                    save_db(db)
                    return self._send_json({"success": True, "deleted_id": task_id})
            return self._send_error_json("Task not found", status=404)
        else:
            self._send_error_json("Endpoint not found", status=404)

def run():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    load_db()
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    server_address = ('127.0.0.1', PORT)
    httpd = http.server.ThreadingHTTPServer(server_address, TaskForgeHandler)
    httpd.daemon_threads = True
    print(f"TaskForge Server running on http://127.0.0.1:{PORT}")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        httpd.server_close()

if __name__ == '__main__':
    run()

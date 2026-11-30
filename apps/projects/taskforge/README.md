# TaskForge v2 REST API Documentation

TaskForge v2 is a lightweight, high-performance task management service featuring real-time data persistence, flexible task filtering, project categorizations, overdue status annotations, and CSV export capabilities.

---

## 🚀 Server Overview

- **Host & Port:** `http://127.0.0.1:5200`
- **Port:** `5200`
- **Data Storage:** `tasks_db.json` (Local JSON file persistence)
- **CORS Support:** Enabled (`Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, POST, PUT, DELETE, OPTIONS`)

---

## 📊 Data Schemas

### Task Object Schema
```json
{
  "id": "1a2b3c4d",
  "title": "Implement feature X",
  "priority": "High",
  "project": "Work",
  "completed": false,
  "due_date": "2025-12-31",
  "is_overdue": false
}
```

- `id` (string): Unique identifier (auto-generated 8-character UUID on creation).
- `title` (string): Task description title (required).
- `priority` (string): Task urgency (`"High"`, `"Medium"`, or `"Low"`). Defaults to `"Medium"`.
- `project` (string): Project group. Defaults to `"General"`.
- `completed` (boolean): Task completion status. Defaults to `false`.
- `due_date` (string): ISO format date (`YYYY-MM-DD`). Defaults to `""`.
- `is_overdue` (boolean): Dynamically computed field indicating whether the task is active and past its due date.

---

## 🔌 API Endpoints Summary

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | System health check & metadata |
| `GET` | `/api/projects` | Fetch list of all project categories |
| `POST` | `/api/projects` | Create a new project category |
| `GET` | `/api/tasks` | Retrieve and filter tasks |
| `POST` | `/api/tasks` | Create a new task |
| `PUT` | `/api/tasks` or `/api/tasks/{id}` | Update an existing task |
| `DELETE` | `/api/tasks` or `/api/tasks/{id}` | Delete a task by ID |
| `GET` | `/api/export/csv` or `/api/tasks/export` | Export tasks as a CSV file |
| `OPTIONS` | `*` | CORS Preflight support |

---

## 📑 Detailed Endpoint Documentation

### 1. System Health Check
- **Endpoint:** `GET /health`
- **Description:** Verifies server runtime health, API version, and current total task count.
- **Response (200 OK):**
  ```json
  {
    "status": "healthy",
    "version": "2.0.0",
    "tasks_count": 5
  }
  ```

---

### 2. Projects Management

#### List Projects
- **Endpoint:** `GET /api/projects`
- **Description:** Returns an array of registered project names.
- **Response (200 OK):**
  ```json
  [
    "General",
    "Work",
    "Personal"
  ]
  ```

#### Add Project
- **Endpoint:** `POST /api/projects`
- **Description:** Adds a new project category. Duplicate entries are ignored.
- **Headers:** `Content-Type: application/json`
- **Request Body:**
  ```json
  {
    "name": "Design System"
  }
  ```
- **Response (200 OK):** Updated project array.
- **Error (400 Bad Request):** `"Project name cannot be empty"`

---

### 3. Tasks Management

#### List & Filter Tasks
- **Endpoint:** `GET /api/tasks`
- **Description:** Fetches tasks with optional query filters.
- **Query Parameters:**
  - `project` (string): Filter by project name (e.g., `?project=Work`). Pass `All` to return all projects.
  - `priority` (string): Filter by priority (`High`, `Medium`, `Low`). Pass `All` to return all priorities.
  - `status` (string): Filter by status (`active`, `completed`, `overdue`, `all`).
  - `search` (string): Case-insensitive search on task title (e.g., `?search=explore`).
- **Response (200 OK):**
  ```json
  [
    {
      "id": "1",
      "title": "Explore TaskForge Features",
      "priority": "High",
      "project": "General",
      "completed": false,
      "due_date": "",
      "is_overdue": false
    }
  ]
  ```

#### Create Task
- **Endpoint:** `POST /api/tasks`
- **Description:** Creates a new task item.
- **Headers:** `Content-Type: application/json`
- **Request Body:**
  ```json
  {
    "title": "Deploy TaskForge to production",
    "priority": "High",
    "project": "Work",
    "due_date": "2025-06-30"
  }
  ```
- **Response (201 Created):** Created task object with auto-generated 8-char `id` and `is_overdue` status.
- **Error (400 Bad Request):** `"Task title cannot be empty"`

#### Update Task
- **Endpoint:** `PUT /api/tasks` or `PUT /api/tasks/{id}`
- **Description:** Updates specific fields of an existing task.
- **Headers:** `Content-Type: application/json`
- **Request Body:**
  ```json
  {
    "id": "1",
    "completed": true
  }
  ```
  *Note: `id` can be specified in the JSON body or in the URL path (`/api/tasks/1`).*
- **Response (200 OK):** Updated task object.
- **Error (400 Bad Request):** `"Task ID is required for update"`
- **Error (404 Not Found):** `"Task not found"`

#### Delete Task
- **Endpoint:** `DELETE /api/tasks/{id}` or `DELETE /api/tasks?id={id}`
- **Description:** Permanently deletes a task by ID.
- **Response (200 OK):**
  ```json
  {
    "success": true,
    "deleted_id": "1"
  }
  ```
- **Error (404 Not Found):** `"Task not found"`

---

### 4. Data Export

#### Export CSV
- **Endpoint:** `GET /api/export/csv` or `GET /api/tasks/export`
- **Description:** Returns all tasks formatted as an RFC 4180 CSV attachment file.
- **Response Headers:**
  - `Content-Type: text/csv; charset=utf-8`
  - `Content-Disposition: attachment; filename="taskforge_tasks.csv"`
- **CSV Format:**
  ```csv
  id,title,priority,project,completed,due_date,is_overdue
  1,"Explore TaskForge Features",High,"General",false,,false
  ```

---

## 🛠 HTTP Status Codes Summary

- `200 OK`: Request succeeded.
- `201 Created`: Resource successfully created.
- `204 No Content`: Successful preflight CORS response.
- `400 Bad Request`: Validation error or invalid JSON body.
- `404 Not Found`: Task or endpoint not found.

---

## 💻 Example cURL Commands

```bash
# Health Check
curl http://127.0.0.1:5200/health

# Get All Tasks
curl http://127.0.0.1:5200/api/tasks

# Search Active High-Priority Tasks in Work Project
curl "http://127.0.0.1:5200/api/tasks?project=Work&priority=High&status=active"

# Create Task
curl -X POST http://127.0.0.1:5200/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"title": "Setup CI/CD pipeline", "priority": "High", "project": "Work", "due_date": "2025-12-01"}'

# Update Task Status to Completed
curl -X PUT http://127.0.0.1:5200/api/tasks/1 \
  -H "Content-Type: application/json" \
  -d '{"completed": true}'

# Delete Task
curl -X DELETE http://127.0.0.1:5200/api/tasks/1

# Export Tasks to CSV
curl -o tasks.csv http://127.0.0.1:5200/api/export/csv
```

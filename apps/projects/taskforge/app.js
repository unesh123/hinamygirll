document.addEventListener('DOMContentLoaded', () => {
  let tasks = [];
  let projects = [];
  let selectedProject = 'All';
  let selectedStatus = 'all';
  let selectedPriority = 'All';
  let searchQuery = '';

  // DOM Elements
  const taskList = document.getElementById('task-list');
  const taskTitleInput = document.getElementById('task-title-input');
  const taskPrioritySelect = document.getElementById('task-priority-select');
  const taskProjectSelect = document.getElementById('task-project-select');
  const taskDueDateInput = document.getElementById('task-due-date-input');
  const createTaskForm = document.getElementById('create-task-form');
  const addProjectForm = document.getElementById('add-project-form');
  const newProjectInput = document.getElementById('new-project-input');
  const projectTabsContainer = document.getElementById('project-tabs-container');
  const totalCountEl = document.getElementById('total-count');
  const pendingCountEl = document.getElementById('pending-count');
  const completedCountEl = document.getElementById('completed-count');
  const overdueCountEl = document.getElementById('overdue-count');
  const currentViewTitle = document.getElementById('current-view-title');
  const statusFilters = document.querySelectorAll('.filter-chip');
  const taskSearchInput = document.getElementById('task-search-input');
  const clearSearchBtn = document.getElementById('clear-search-btn');
  const filterPrioritySelect = document.getElementById('filter-priority-select');
  const exportCsvBtn = document.getElementById('export-csv-btn');
  const loadingSpinner = document.getElementById('loading-spinner');
  const toastEl = document.getElementById('toast');

  // Set default min date to today for convenience
  const todayIso = new Date().toISOString().split('T')[0];

  // Initial Data Fetch
  fetchProjects();
  fetchTasks();

  // Event Listeners
  createTaskForm.addEventListener('submit', (e) => {
    e.preventDefault();
    addTask();
  });

  addProjectForm.addEventListener('submit', (e) => {
    e.preventDefault();
    addProject();
  });

  statusFilters.forEach(chip => {
    chip.addEventListener('click', () => {
      statusFilters.forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      selectedStatus = chip.dataset.status;
      fetchTasks();
    });
  });

  filterPrioritySelect.addEventListener('change', () => {
    selectedPriority = filterPrioritySelect.value;
    fetchTasks();
  });

  let searchTimeout = null;
  taskSearchInput.addEventListener('input', () => {
    searchQuery = taskSearchInput.value.trim();
    if (searchQuery) {
      clearSearchBtn.classList.remove('hidden');
    } else {
      clearSearchBtn.classList.add('hidden');
    }
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
      fetchTasks();
    }, 200);
  });

  clearSearchBtn.addEventListener('click', () => {
    taskSearchInput.value = '';
    searchQuery = '';
    clearSearchBtn.classList.add('hidden');
    fetchTasks();
  });

  exportCsvBtn.addEventListener('click', () => {
    exportCsv();
  });

  function showToast(message, type = 'success') {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = `toast ${type}`;
    setTimeout(() => {
      toastEl.className = 'toast hidden';
    }, 3000);
  }

  function showLoading(show) {
    if (!loadingSpinner) return;
    if (show) {
      loadingSpinner.classList.remove('hidden');
    } else {
      loadingSpinner.classList.add('hidden');
    }
  }

  async function fetchProjects() {
    try {
      const res = await fetch('/api/projects');
      if (!res.ok) throw new Error('Failed to load projects');
      projects = await res.json();
      renderProjects();
    } catch (err) {
      console.error('Error fetching projects:', err);
      showToast('Error loading projects: ' + err.message, 'error');
    }
  }

  async function fetchTasks() {
    showLoading(true);
    try {
      const params = new URLSearchParams();
      if (selectedProject !== 'All') params.set('project', selectedProject);
      if (selectedPriority !== 'All') params.set('priority', selectedPriority);
      if (selectedStatus !== 'all') params.set('status', selectedStatus);
      if (searchQuery) params.set('search', searchQuery);

      const url = `/api/tasks?${params.toString()}`;
      const res = await fetch(url);
      if (!res.ok) throw new Error('Failed to load tasks');
      tasks = await res.json();
      renderTasks();
      updateStats();
    } catch (err) {
      console.error('Error fetching tasks:', err);
      showToast('Error loading tasks: ' + err.message, 'error');
    } finally {
      showLoading(false);
    }
  }

  async function addTask() {
    const title = taskTitleInput.value.trim();
    const priority = taskPrioritySelect.value;
    const project = taskProjectSelect.value;
    const due_date = taskDueDateInput ? taskDueDateInput.value.trim() : '';

    if (!title) {
      showToast('Please enter a task title', 'error');
      return;
    }

    showLoading(true);
    try {
      const res = await fetch('/api/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, priority, project, due_date })
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || 'Failed to create task');
      }

      taskTitleInput.value = '';
      if (taskDueDateInput) taskDueDateInput.value = '';
      showToast(`Task "${title}" created successfully!`);
      fetchTasks();
    } catch (err) {
      console.error('Error adding task:', err);
      showToast(err.message, 'error');
    } finally {
      showLoading(false);
    }
  }

  async function addProject() {
    const name = newProjectInput.value.trim();
    if (!name) return;

    showLoading(true);
    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to add project');
      newProjectInput.value = '';
      showToast(`Project "${name}" added`);
      fetchProjects();
    } catch (err) {
      console.error('Error adding project:', err);
      showToast(err.message, 'error');
    } finally {
      showLoading(false);
    }
  }

  window.toggleTask = async function(id, completed) {
    showLoading(true);
    try {
      const res = await fetch('/api/tasks', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, completed })
      });
      if (!res.ok) throw new Error('Failed to update task');
      showToast(completed ? 'Task marked complete' : 'Task marked active');
      fetchTasks();
    } catch (err) {
      console.error('Error toggling task:', err);
      showToast(err.message, 'error');
    } finally {
      showLoading(false);
    }
  };

  window.deleteTask = async function(id) {
    showLoading(true);
    try {
      const res = await fetch(`/api/tasks?id=${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Failed to delete task');
      showToast('Task deleted successfully');
      fetchTasks();
    } catch (err) {
      console.error('Error deleting task:', err);
      showToast(err.message, 'error');
    } finally {
      showLoading(false);
    }
  };

  function exportCsv() {
    showToast('Exporting tasks to CSV...');
    window.location.href = '/api/export/csv';
  }

  function renderProjects() {
    projectTabsContainer.innerHTML = `<button class="tab-btn ${selectedProject === 'All' ? 'active' : ''}" data-project="All">⚡ All Projects</button>`;
    taskProjectSelect.innerHTML = '';

    projects.forEach(proj => {
      const btn = document.createElement('button');
      btn.className = `tab-btn ${selectedProject === proj ? 'active' : ''}`;
      btn.dataset.project = proj;
      btn.textContent = `# ${proj}`;
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        selectedProject = proj;
        currentViewTitle.textContent = `${proj} Tasks`;
        fetchTasks();
      });
      projectTabsContainer.appendChild(btn);

      const option = document.createElement('option');
      option.value = proj;
      option.textContent = proj;
      taskProjectSelect.appendChild(option);
    });

    projectTabsContainer.firstElementChild.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      projectTabsContainer.firstElementChild.classList.add('active');
      selectedProject = 'All';
      currentViewTitle.textContent = 'All Tasks';
      fetchTasks();
    });
  }

  function renderTasks() {
    taskList.innerHTML = '';

    if (tasks.length === 0) {
      const emptyLi = document.createElement('li');
      emptyLi.className = 'task-item';
      emptyLi.style.justifyContent = 'center';
      emptyLi.style.color = 'var(--text-muted)';
      emptyLi.style.padding = '30px';
      emptyLi.innerHTML = `<span>No tasks match the active filters.</span>`;
      taskList.appendChild(emptyLi);
      return;
    }

    tasks.forEach(task => {
      const li = document.createElement('li');
      const isOverdue = Boolean(task.is_overdue || (!task.completed && task.due_date && task.due_date < todayIso));
      li.className = `task-item ${task.completed ? 'completed' : ''} ${isOverdue ? 'is-overdue' : ''}`;
      li.dataset.taskId = task.id;

      // Meta tags
      let metaHtml = `
        <span class="tag tag-priority-${task.priority}">${task.priority}</span>
        <span class="tag tag-project">#${escapeHtml(task.project || 'General')}</span>
      `;

      if (isOverdue) {
        metaHtml += `<span class="tag tag-overdue">⚠️ Overdue (${escapeHtml(task.due_date)})</span>`;
      } else if (task.due_date) {
        metaHtml += `<span class="tag tag-due-date">📅 Due ${escapeHtml(task.due_date)}</span>`;
      }

      li.innerHTML = `
        <div class="task-left">
          <input type="checkbox" class="task-checkbox" ${task.completed ? 'checked' : ''} onchange="toggleTask('${task.id}', this.checked)" title="Mark as complete">
          <div class="task-details">
            <span class="task-title">${escapeHtml(task.title)}</span>
            <div class="task-meta">${metaHtml}</div>
          </div>
        </div>
        <button class="btn-delete" onclick="deleteTask('${task.id}')" title="Delete Task">🗑️</button>
      `;
      taskList.appendChild(li);
    });
  }

  async function updateStats() {
    try {
      // Fetch full unfiltered task set for accurate dashboard counts
      const res = await fetch('/api/tasks');
      if (!res.ok) return;
      const allTasks = await res.json();

      const total = allTasks.length;
      const completed = allTasks.filter(t => t.completed).length;
      const pending = total - completed;
      const overdue = allTasks.filter(t => t.is_overdue || (!t.completed && t.due_date && t.due_date < todayIso)).length;

      if (totalCountEl) totalCountEl.textContent = total;
      if (completedCountEl) completedCountEl.textContent = completed;
      if (pendingCountEl) pendingCountEl.textContent = pending;
      if (overdueCountEl) overdueCountEl.textContent = overdue;
    } catch (e) {
      console.warn('Could not update global stats:', e);
    }
  }

  function escapeHtml(str) {
    if (!str) return '';
    return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
  }
});

// Interactive Features for HINA OS Landing Page

// Counter Animation
function animateCounters() {
    const counters = [
        { id: 'stat1', target: 12, suffix: 'ms' },
        { id: 'stat2', target: 99.8, suffix: '%' },
        { id: 'stat3', target: 28, suffix: '+' },
        { id: 'stat4', target: 1420, suffix: '+' }
    ];

    counters.forEach(c => {
        const el = document.getElementById(c.id);
        if (!el) return;
        let current = 0;
        const step = c.target / 50;
        const timer = setInterval(() => {
            current += step;
            if (current >= c.target) {
                current = c.target;
                clearInterval(timer);
            }
            el.innerText = (c.target % 1 === 0 ? Math.floor(current) : current.toFixed(1)) + c.suffix;
        }, 30);
    });
}

// Terminal Commands Logic
const commands = {
    help: "Available commands: <span class='text-purple-400'>status</span>, <span class='text-pink-400'>build</span>, <span class='text-cyan-400'>inspect</span>, <span class='text-emerald-400'>render-reel</span>, <span class='text-amber-400'>clear</span>",
    status: "<span class='text-emerald-400'>✓ Kernel running</span> | ReAct Loop: ACTIVE | CPU: 1.8% | Memory: 380MB | Verification: 100%",
    build: "<span class='text-yellow-400'>[BUILD]</span> Synthesizing full-stack React + Node.js environment...\n<span class='text-emerald-400'>✓ Build complete in 420ms!</span>",
    inspect: "<span class='text-cyan-400'>[INSPECT]</span> Port 5200 active. Playwright session initialized. Browser DOM verified.",
    'render-reel': "<span class='text-pink-400'>[MOTION]</span> Rendering 9:16 Kinetic Typography Reel...\n<span class='text-emerald-400'>✓ Saved to output/reels/hina_showcase.mp4 (14.0s @ 60fps)</span>",
};

function handleTerminalInput(e) {
    if (e.key === 'Enter') {
        const inputEl = document.getElementById('terminal-input');
        const cmd = inputEl.value.trim().toLowerCase();
        const outputEl = document.getElementById('terminal-output');

        if (!cmd) return;

        // Print command
        const cmdDiv = document.createElement('div');
        cmdDiv.className = 'text-purple-400 font-semibold';
        cmdDiv.innerHTML = `hina@autonomous:~$ <span class="text-white">${escapeHtml(cmd)}</span>`;
        outputEl.appendChild(cmdDiv);

        // Process response
        const resDiv = document.createElement('div');
        resDiv.className = 'text-slate-300 ml-2 whitespace-pre-wrap';

        if (cmd === 'clear') {
            outputEl.innerHTML = '';
            inputEl.value = '';
            return;
        } else if (commands[cmd]) {
            resDiv.innerHTML = commands[cmd];
        } else {
            resDiv.innerHTML = `<span class="text-red-400">Command not recognized: '${escapeHtml(cmd)}'. Type <span class="text-purple-400">help</span> for assistance.</span>`;
        }

        outputEl.appendChild(resDiv);
        inputEl.value = '';
        outputEl.scrollTop = outputEl.scrollHeight;
    }
}

function clearTerminal() {
    document.getElementById('terminal-output').innerHTML = '<div class="text-slate-500">Terminal reset.</div>';
}

function runSampleTask() {
    const outputEl = document.getElementById('terminal-output');
    document.getElementById('terminal').scrollIntoView({ behavior: 'smooth' });

    const logs = [
        "<span class='text-purple-400'>[TASK STARTED]</span> User requested autonomous site optimization",
        "<span class='text-blue-400'>[ANALYSIS]</span> Scanning Tailwind configuration and DOM metrics...",
        "<span class='text-yellow-400'>[PATCHING]</span> Optimizing CSS layer rendering and JS event loop...",
        "<span class='text-emerald-400'>[SUCCESS]</span> All unit tests passed! Zero regression detected."
    ];

    logs.forEach((log, index) => {
        setTimeout(() => {
            const div = document.createElement('div');
            div.className = 'text-slate-300 ml-2';
            div.innerHTML = log;
            outputEl.appendChild(div);
            outputEl.scrollTop = outputEl.scrollHeight;
        }, index * 600);
    });
}

function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// Init animations on DOM Content Loaded
document.addEventListener('DOMContentLoaded', () => {
    animateCounters();
});

// Polling interval (ms)
const POLL_MS = 5000;

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  return res.json();
}

function fmtDate(iso) {
  const d = new Date(iso);
  return d.toLocaleString();
}

function renderMeta(meta) {
  const el = document.getElementById('meta');
  el.innerHTML = `
    <p><strong>Now:</strong> ${fmtDate(meta.now_iso)}</p>
    <p><strong>Makespan:</strong> ${meta.makespan_minutes} minutes &nbsp;&nbsp;
       <strong>Idle M1:</strong> ${meta.idle_m1_minutes} min &nbsp;&nbsp;
       <strong>Idle M2:</strong> ${meta.idle_m2_minutes} min
    </p>
  `;
}

function renderSequence(sequence) {
  const el = document.getElementById('sequenceDiv');
  if (!sequence || sequence.length === 0) {
    el.innerHTML = `<p>No pending samples.</p>`;
    return;
  }
  const names = sequence.map(s => s.sample_name);
  el.innerHTML = `<p><strong>Recommended Sequence:</strong> ${names.join(' → ')}</p>`;
}

function renderTable(schedule) {
  const el = document.getElementById('tableDiv');
  if (!schedule || schedule.length === 0) {
    el.innerHTML = `<p>No schedule to display.</p>`;
    return;
  }
  let html = `<table class="data"><tr>
    <th>Sample</th><th>Prep start</th><th>Prep end</th><th>Analysis start</th><th>Analysis end</th>
    <th>Action</th></tr>`;
  schedule.forEach(s => {
    html += `<tr>
      <td>${s.sample_name}</td>
      <td>${fmtDate(s.m1_start)}</td>
      <td>${fmtDate(s.m1_finish)}</td>
      <td>${fmtDate(s.m2_start)}</td>
      <td>${fmtDate(s.m2_finish)}</td>
      <td>
        <button onclick="updateStatus(${s.id}, 'in_progress')">Mark In Progress</button>
        <button onclick="updateStatus(${s.id}, 'completed')">Mark Completed</button>
      </td>
    </tr>`;
  });
  html += `</table>`;
  el.innerHTML = html;
}

async function updateStatus(id, status) {
  await api('/api/update_status', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({id, status})
  });
  // refresh immediately
  await refresh();
}

function makeGantt(schedule) {
  // Plotly expects arrays of dicts per trace; we'll create two traces: M1 and M2
  if (!schedule || schedule.length === 0) {
    Plotly.newPlot('gantt', [{x:[0], y:[0], type:'scatter'}], {});
    return;
  }

  // Build tasks: one trace per machine, using bars
  const m1_tasks = schedule.map(s => ({
    Task: 'M1 - Prep',
    Start: s.m1_start,
    Finish: s.m1_finish,
    Resource: s.sample_name
  }));
  const m2_tasks = schedule.map(s => ({
    Task: 'M2 - Analysis',
    Start: s.m2_start,
    Finish: s.m2_finish,
    Resource: s.sample_name
  }));

  // For Plotly Gantt-like chart we'll create one bar per sample per machine using barh with time values
  const traceM1 = {
    x: schedule.map(s => (new Date(s.m1_finish) - new Date(s.m1_start)) / 1000 / 60), // duration in minutes
    y: schedule.map(s => s.sample_name),
    base: schedule.map(s => new Date(s.m1_start)),
    type: 'bar',
    orientation: 'h',
    name: 'M1 - Prep',
    marker: {opacity:0.7},
    hoverinfo: 'x+name+y',
  };

  const traceM2 = {
    x: schedule.map(s => (new Date(s.m2_finish) - new Date(s.m2_start)) / 1000 / 60),
    y: schedule.map(s => s.sample_name),
    base: schedule.map(s => new Date(s.m2_start)),
    type: 'bar',
    orientation: 'h',
    name: 'M2 - Analysis',
    marker: {opacity:0.7},
    hoverinfo: 'x+name+y',
  };

  const data = [traceM1, traceM2];

  const layout = {
    barmode: 'stack',
    title: 'Gantt-like Timeline (minutes)',
    xaxis: {
      type: 'date',
      title: 'Time'
    },
    margin: {l: 150}
  };

  // Plotly supports "base" as date objects
  Plotly.newPlot('gantt', data, layout, {displayModeBar: false});
}

async function refresh() {
  try {
    const json = await api('/api/schedule');
    renderMeta(json.meta);
    renderSequence(json.sequence);
    renderTable(json.schedule);
    makeGantt(json.schedule);
  } catch (e) {
    console.error('refresh error', e);
  }
}

document.getElementById('addForm').addEventListener('submit', async (evt) => {
  evt.preventDefault();
  const name = document.getElementById('sample_name').value.trim();
  const prep = parseInt(document.getElementById('prep_time').value, 10);
  const analysis = parseInt(document.getElementById('analysis_time').value, 10);
  if (!name || isNaN(prep) || isNaN(analysis)) return alert('Please enter valid values');
  await api('/api/add_sample', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({sample_name: name, prep_time: prep, analysis_time: analysis})
  });
  document.getElementById('sample_name').value = '';
  document.getElementById('prep_time').value = '';
  document.getElementById('analysis_time').value = '';
  await refresh();
});

document.getElementById('clearAll').addEventListener('click', async () => {
  if (!confirm('Delete all samples?')) return;
  await api('/api/clear_all', {method: 'POST'});
  await refresh();
});

// initial fetch + polling
refresh();
setInterval(refresh, POLL_MS);

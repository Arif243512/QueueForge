
const $ = (id) => document.getElementById(id);

const statuses = [
    "completed",
    "running",
    "pending",
    "failed",
    "cancelled"
];

const colors = {
    completed: "#22c55e",
    running: "#3b82f6",
    pending: "#eab308",
    failed: "#ef4444",
    cancelled: "#64748b"
};

const payloadTemplates = {
    add: {
        a: 15,
        b: 27
    },

    calculate_statistics: {
        values: [10, 20, 30, 40, 50]
    },

    delayed_task: {
        seconds: 15
    },

    failing_task: {},

    analyze_csv: {
        filename: "sales.csv"
    }
};

let refreshing = false;
let refreshRequested = false;


// API CLIENT

async function request(path, options = {}) {

    const response = await fetch(path, {
        ...options,

        headers: {
            "Content-Type": "application/json",
            ...options.headers
        }
    });

    const data = await response.json();

    if (!response.ok) {

        const message =
            typeof data.detail === "string"
                ? data.detail
                : JSON.stringify(data.detail || data);

        throw new Error(message);
    }

    return data;
}


// NOTIFICATIONS

function notify(message, isError = false) {

    const element = $("notification");

    element.textContent = message;

    element.style.color = isError
        ? "#f87171"
        : "#4ade80";
}


// TASK REGISTRY

async function loadTasks() {

    const data = await request("/tasks");

    const select = $("task-name");

    select.replaceChildren();

    for (const task of data.tasks) {

        const option = document.createElement("option");

        option.value = task;
        option.textContent = task;

        select.appendChild(option);
    }

    updatePayloadTemplate();
}


function updatePayloadTemplate() {

    const task = $("task-name").value;

    $("payload").value = JSON.stringify(
        payloadTemplates[task] || {},
        null,
        4
    );
}


// METRICS

function renderMetrics(metrics) {

    for (const status of ["total", ...statuses]) {

        $(`metric-${status}`).textContent =
            metrics[status] || 0;
    }

    renderDistribution(metrics);
}


function renderDistribution(metrics) {

    const bar = $("distribution-bar");
    const legend = $("distribution-legend");

    bar.replaceChildren();
    legend.replaceChildren();

    for (const status of statuses) {

        const count = metrics[status] || 0;

        const percentage = metrics.total
            ? count / metrics.total * 100
            : 0;

        const segment = document.createElement("div");

        segment.className = "distribution-segment";
        segment.style.width = `${percentage}%`;
        segment.style.background = colors[status];

        segment.title =
            `${status}: ${count} (${percentage.toFixed(1)}%)`;

        bar.appendChild(segment);

        const item = document.createElement("div");
        item.className = "legend-item";

        const dot = document.createElement("span");
        dot.className = "legend-dot";
        dot.style.background = colors[status];

        const text = document.createElement("span");
        text.textContent = `${status}: ${count}`;

        item.append(dot, text);
        legend.appendChild(item);
    }
}


// JOB TABLE

function createCell(row, value) {

    const cell = document.createElement("td");

    cell.textContent = value;

    row.appendChild(cell);

    return cell;
}


function formatTimestamp(timestamp) {

    if (timestamp == null) {
        return "-";
    }

    return new Date(timestamp * 1000).toLocaleString();
}


function renderJobs(jobs) {

    const table = $("jobs-table");

    table.replaceChildren();

    if (jobs.length === 0) {

        const row = document.createElement("tr");
        const cell = createCell(row, "No jobs found.");

        cell.colSpan = 6;

        table.appendChild(row);

        return;
    }

    for (const job of jobs) {

        const row = document.createElement("tr");

        const idCell = createCell(
            row,
            job.id.slice(0, 8)
        );

        idCell.title = job.id;

        createCell(row, job.name);

        const statusCell = document.createElement("td");
        const badge = document.createElement("span");

        badge.className = `status status-${job.status}`;
        badge.textContent = job.status;

        statusCell.appendChild(badge);
        row.appendChild(statusCell);

        createCell(
            row,
            `${job.attempts}/${job.max_attempts}`
        );

        createCell(
            row,
            formatTimestamp(job.created_at)
        );

        const actions = document.createElement("td");

        actions.className = "actions";

        const view = document.createElement("button");

        view.textContent = "View";
        view.className = "secondary";

        view.addEventListener(
            "click",
            () => viewJob(job.id)
        );

        actions.appendChild(view);

        if (job.status === "pending") {

            const cancel = document.createElement("button");

            cancel.textContent = "Cancel";
            cancel.className = "danger";

            cancel.addEventListener(
                "click",
                () => cancelJob(job.id)
            );

            actions.appendChild(cancel);
        }

        row.appendChild(actions);

        table.appendChild(row);
    }
}


// JOB SUBMISSION

async function submitJob(event) {

    event.preventDefault();

    const button = $("submit-button");

    button.disabled = true;

    try {

        const payload = JSON.parse($("payload").value);

        if (
            payload === null ||
            typeof payload !== "object" ||
            Array.isArray(payload)
        ) {
            throw new Error("Payload must be a JSON object");
        }

        const body = {
            name: $("task-name").value,
            payload: payload,

            max_attempts:
                Number($("max-attempts").value),

            delay_seconds:
                Number($("delay-seconds").value),

            idempotency_key:
                $("idempotency-key").value.trim() || null
        };

        const job = await request("/jobs", {

            method: "POST",

            body: JSON.stringify(body)
        });

        notify(`Job accepted: ${job.id}`);

        await refreshDashboard();

    } catch (error) {

        notify(error.message, true);

    } finally {

        button.disabled = false;
    }
}


// JOB CANCELLATION

async function cancelJob(jobId) {

    if (!window.confirm("Cancel this pending job?")) {
        return;
    }

    try {

        await request(
            `/jobs/${encodeURIComponent(jobId)}/cancel`,
            { method: "POST" }
        );

        notify(`Job cancelled: ${jobId}`);

        await refreshDashboard();

    } catch (error) {

        notify(error.message, true);
    }
}


// JOB DETAILS

async function viewJob(jobId) {

    try {

        const job = await request(
            `/jobs/${encodeURIComponent(jobId)}`
        );

        $("job-details").textContent =
            JSON.stringify(job, null, 4);

        renderCsvSummary(job);

        $("job-dialog").showModal();

    } catch (error) {

        notify(error.message, true);
    }
}


// CSV ANALYSIS

function renderCsvSummary(job) {

    const container = $("csv-summary");

    container.replaceChildren();

    if (
        job.name !== "analyze_csv" ||
        job.status !== "completed" ||
        !job.result
    ) {
        return;
    }

    const result = job.result;

    const title = document.createElement("h2");

    title.textContent = "CSV Analysis Summary";

    container.appendChild(title);

    const summary = document.createElement("p");

    summary.textContent =
        `${result.row_count} rows | ` +
        `${result.column_count} columns | ` +
        `${result.total_missing_values} missing values`;

    container.appendChild(summary);

    const wrapper = document.createElement("div");

    wrapper.className = "table-container";

    const table = document.createElement("table");

    const header = document.createElement("tr");

    for (const name of [
        "Column", "Count", "Mean",
        "Median", "Min", "Max", "Missing"
    ]) {

        const cell = document.createElement("th");

        cell.textContent = name;

        header.appendChild(cell);
    }

    table.appendChild(header);

    for (const [column, stats] of Object.entries(
        result.numeric_columns
    )) {

        const row = document.createElement("tr");

        createCell(row, column);
        createCell(row, stats.count);
        createCell(row, stats.mean.toFixed(2));
        createCell(row, stats.median.toFixed(2));
        createCell(row, stats.min.toFixed(2));
        createCell(row, stats.max.toFixed(2));
        createCell(row, result.missing_values[column]);

        table.appendChild(row);
    }

    wrapper.appendChild(table);

    container.appendChild(wrapper);
}


// LIVE REFRESH

async function refreshDashboard() {

    if (refreshing) {

        refreshRequested = true;

        return;
    }

    refreshing = true;

    try {

        const status = $("status-filter").value;

        const params = new URLSearchParams({
            limit: "100"
        });

        if (status) {
            params.set("status", status);
        }

        const [metrics, jobs] = await Promise.all([

            request("/metrics"),

            request(`/jobs?${params.toString()}`)
        ]);

        renderMetrics(metrics);

        renderJobs(jobs);

        $("connection-status").textContent = "● Online";
        $("connection-status").className = "online";

        $("last-updated").textContent =
            "Last updated: " +
            new Date().toLocaleTimeString();

    } catch (error) {

        $("connection-status").textContent = "● Offline";
        $("connection-status").className = "offline";

        notify(error.message, true);

    } finally {

        refreshing = false;

        if (refreshRequested) {

            refreshRequested = false;

            void refreshDashboard();
        }
    }
}


// APPLICATION INITIALIZATION

async function initialize() {

    $("job-form").addEventListener(
        "submit",
        submitJob
    );

    $("task-name").addEventListener(
        "change",
        updatePayloadTemplate
    );

    $("status-filter").addEventListener(
        "change",
        refreshDashboard
    );

    $("refresh-button").addEventListener(
        "click",
        refreshDashboard
    );

    $("close-dialog").addEventListener(
        "click",
        () => $("job-dialog").close()
    );

    try {

        await loadTasks();

    } catch (error) {

        notify(error.message, true);
    }

    await refreshDashboard();

    setInterval(refreshDashboard, 2000);
}


document.addEventListener(
    "DOMContentLoaded",
    initialize
);

import { useCallback, useEffect, useState } from "react";

const API = "http://127.0.0.1:8000";

const FILE_ICONS = {
  pdf: "📄",
  md: "📝",
  txt: "📃",
  docx: "📘",
  mp3: "🎵",
  mp4: "🎬",
  m4a: "🎵",
  wav: "🎵",
};

function fileIcon(type) {
  return FILE_ICONS[type] ?? "📎";
}

function formatDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  } catch {
    return iso;
  }
}

function basename(path) {
  return path.split("/").pop() ?? path;
}

export default function FileManager({ onToast }) {
  const [folders, setFolders] = useState([]);
  const [files, setFiles] = useState([]);
  const [newFolder, setNewFolder] = useState("");
  const [dragging, setDragging] = useState(false);
  const [status, setStatus] = useState({ model: "", chunks: 0 });

  useEffect(() => {
    loadSettings();
    loadFiles();
    loadStatus();
  }, []);

  async function loadSettings() {
    const data = await fetch(`${API}/settings`).then((r) => r.json()).catch(() => ({ watched_folders: [] }));
    setFolders(data.watched_folders ?? []);
  }

  async function loadFiles() {
    const data = await fetch(`${API}/files`).then((r) => r.json()).catch(() => []);
    setFiles(data);
  }

  async function loadStatus() {
    const data = await fetch(`${API}/status`).then((r) => r.json()).catch(() => ({}));
    setStatus({ model: data.model ?? "", chunks: data.document_chunks ?? 0 });
  }

  async function saveSettings(updatedFolders) {
    await fetch(`${API}/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ watched_folders: updatedFolders }),
    });
  }

  async function addFolder() {
    const path = newFolder.trim();
    if (!path || folders.includes(path)) return;
    const updated = [...folders, path];
    setFolders(updated);
    setNewFolder("");
    await saveSettings(updated);
    onToast?.(`Watching ${basename(path)}`);
  }

  async function removeFolder(path) {
    const updated = folders.filter((f) => f !== path);
    setFolders(updated);
    await saveSettings(updated);
  }

  async function ingestPath(path) {
    onToast?.(`Ingesting ${basename(path)}…`);
    try {
      const results = await fetch(`${API}/ingest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path }),
      }).then((r) => r.json());

      const total = results.reduce((s, r) => s + r.chunk_count, 0);
      const skipped = results.filter((r) => r.skipped).length;
      onToast?.(`Done — ${total} chunks indexed${skipped ? `, ${skipped} skipped` : ""}`);
      loadFiles();
      loadStatus();
    } catch (err) {
      onToast?.(`Ingest error: ${err.message}`, "error");
    }
  }

  async function deleteFile(sourcePath) {
    await fetch(`${API}/files/${encodeURIComponent(sourcePath)}`, { method: "DELETE" });
    setFiles((prev) => prev.filter((f) => f.source_path !== sourcePath));
    loadStatus();
  }

  const onDragOver = useCallback((e) => {
    e.preventDefault();
    setDragging(true);
  }, []);

  const onDragLeave = useCallback(() => setDragging(false), []);

  const onDrop = useCallback(async (e) => {
    e.preventDefault();
    setDragging(false);
    const items = Array.from(e.dataTransfer.files);
    for (const item of items) {
      // In Tauri, file.path gives the real path
      const path = item.path ?? item.name;
      if (path) await ingestPath(path);
    }
  }, [folders]);

  return (
    <div
      className="fm-container"
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      {dragging && (
        <div className="drop-overlay">Drop to ingest</div>
      )}

      <div className="fm-header">
        <h2>File Manager</h2>
      </div>

      <div className="fm-body">
        <div className="fm-panel folders">
          <div className="fm-panel-header">
            <span>Watched Folders</span>
            <span>{folders.length}</span>
          </div>
          <div className="fm-panel-content">
            {folders.map((f) => (
              <div key={f} className="folder-item">
                <span>📁</span>
                <span className="folder-path" title={f}>{f}</span>
                <button className="icon-btn" onClick={() => removeFolder(f)} title="Remove">✕</button>
              </div>
            ))}
          </div>
          <div className="add-folder-row">
            <input
              className="add-folder-input"
              value={newFolder}
              onChange={(e) => setNewFolder(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && addFolder()}
              placeholder="/path/to/folder"
            />
            <button className="add-btn" onClick={addFolder}>Add</button>
          </div>
        </div>

        <div className="fm-panel files">
          <div className="fm-panel-header">
            <span>Indexed Files</span>
            <span>{files.length}</span>
          </div>
          <div className="fm-panel-content">
            {files.length === 0 && (
              <div style={{ padding: "24px 16px", color: "var(--text-muted)", fontSize: 13 }}>
                No files indexed yet. Add a watched folder or drop files here.
              </div>
            )}
            {files.map((f) => (
              <div key={f.source_path} className="file-item">
                <span className="file-icon">{fileIcon(f.file_type)}</span>
                <div className="file-info">
                  <div className="file-name" title={f.source_path}>{basename(f.source_path)}</div>
                  <div className="file-meta">
                    {f.chunk_count} chunks · {formatDate(f.ingested_at)}
                  </div>
                </div>
                <button
                  className="icon-btn"
                  onClick={() => deleteFile(f.source_path)}
                  title="Remove from index"
                >
                  🗑
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="fm-status">
        <span>Model: {status.model || "—"}</span>
        <span>{status.chunks.toLocaleString()} total chunks</span>
      </div>
    </div>
  );
}

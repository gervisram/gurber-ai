import { invoke } from "@tauri-apps/api/core";

export default function CitationChip({ source }) {
  const label = `${source.filename} p.${source.page_number}`;

  async function handleClick() {
    try {
      await invoke("open_file", { path: source.full_path });
    } catch {
      // fallback: try opener plugin
      try {
        const { open } = await import("@tauri-apps/plugin-opener");
        await open(source.full_path);
      } catch {
        // silently ignore if we can't open — the path is still visible as text
      }
    }
  }

  return (
    <button className="citation-chip" onClick={handleClick} title={source.full_path}>
      <span>📄</span>
      <span>{label}</span>
    </button>
  );
}

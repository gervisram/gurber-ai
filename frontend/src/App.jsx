import { useEffect, useState } from "react";
import "./App.css";
import Chat from "./Chat";
import FileManager from "./FileManager";

const API = "http://127.0.0.1:8000";

export default function App() {
  const [view, setView] = useState("chat");
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [toast, setToast] = useState(null);

  useEffect(() => {
    loadConversations();
  }, []);

  async function loadConversations() {
    const data = await fetch(`${API}/conversations`).then((r) => r.json()).catch(() => []);
    setConversations(data);
  }

  async function newChat() {
    const data = await fetch(`${API}/conversations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: "New Chat" }),
    }).then((r) => r.json());
    setConversations((prev) => [data, ...prev]);
    setActiveConvId(data.id);
    setView("chat");
  }

  async function deleteConversation(id, e) {
    e.stopPropagation();
    await fetch(`${API}/conversations/${id}`, { method: "DELETE" });
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeConvId === id) setActiveConvId(null);
  }

  async function handleFirstMessage(title) {
    if (!activeConvId) return;
    await fetch(`${API}/conversations/${activeConvId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }).catch(() => {});
    setConversations((prev) =>
      prev.map((c) => (c.id === activeConvId ? { ...c, title } : c))
    );
  }

  function showToast(message, type = "info") {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  }

  return (
    <div className="app-layout">
      <div className="sidebar">
        <div className="sidebar-header">Gurber</div>

        <div className="sidebar-nav">
          <button
            className={`nav-btn${view === "chat" ? " active" : ""}`}
            onClick={() => setView("chat")}
          >
            Chat
          </button>
          <button
            className={`nav-btn${view === "files" ? " active" : ""}`}
            onClick={() => setView("files")}
          >
            Files
          </button>
        </div>

        <div className="sidebar-divider" />

        {view === "chat" && (
          <>
            <button className="new-chat-btn" onClick={newChat}>
              + New Chat
            </button>
            <div className="conversation-list">
              {conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`conv-item${activeConvId === conv.id ? " active" : ""}`}
                  onClick={() => { setActiveConvId(conv.id); setView("chat"); }}
                >
                  <span className="conv-title">{conv.title}</span>
                  <button
                    className="conv-delete"
                    onClick={(e) => deleteConversation(conv.id, e)}
                    title="Delete"
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      <div className="main-area">
        {view === "chat" && (
          <Chat
            conversationId={activeConvId}
            onFirstMessage={handleFirstMessage}
          />
        )}
        {view === "files" && (
          <FileManager onToast={showToast} />
        )}
      </div>

      {toast && (
        <div className={`toast${toast.type === "error" ? " error" : ""}`}>
          {toast.message}
        </div>
      )}
    </div>
  );
}

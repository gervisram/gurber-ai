import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import CitationChip from "./components/CitationChip";

const API = "http://127.0.0.1:8000";

export default function Chat({ conversationId, onFirstMessage }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [searchFiles, setSearchFiles] = useState(true);
  const bottomRef = useRef(null);
  const textareaRef = useRef(null);

  // load existing messages when conversation changes
  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      return;
    }
    fetch(`${API}/conversations/${conversationId}`)
      .then((r) => r.json())
      .then(setMessages)
      .catch(() => {});
  }, [conversationId]);

  // auto-scroll
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function sendMessage() {
    const question = input.trim();
    if (!question || streaming) return;

    setInput("");
    setStreaming(true);

    const userMsg = { id: crypto.randomUUID(), role: "user", content: question, sources: [] };
    const assistantMsg = {
      id: crypto.randomUUID(),
      role: "assistant",
      content: "",
      sources: [],
      streaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);

    if (onFirstMessage && messages.length === 0) {
      onFirstMessage(question.slice(0, 40));
    }

    try {
      const resp = await fetch(`${API}/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, conversation_id: conversationId, search_files: searchFiles }),
      });

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const payload = line.slice(6).trim();
          if (payload === "[DONE]") break;

          try {
            const data = JSON.parse(payload);
            if (data.type === "token") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsg.id ? { ...m, content: m.content + data.content } : m
                )
              );
            } else if (data.type === "sources") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsg.id ? { ...m, sources: data.sources, streaming: false } : m
                )
              );
            } else if (data.error) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsg.id
                    ? { ...m, content: `Error: ${data.error}`, streaming: false }
                    : m
                )
              );
            }
          } catch {
            // malformed SSE line — skip
          }
        }
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id
            ? { ...m, content: `Connection error: ${err.message}`, streaming: false }
            : m
        )
      );
    } finally {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantMsg.id ? { ...m, streaming: false } : m))
      );
      setStreaming(false);
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  }

  function autoResize(e) {
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 200) + "px";
  }

  if (!conversationId) {
    return (
      <div className="chat-container">
        <div className="empty-chat">
          <h2>Gurber AI</h2>
          <p>Select a conversation or start a new one</p>
        </div>
      </div>
    );
  }

  return (
    <div className="chat-container">
      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="empty-chat">
            <h2>New conversation</h2>
            <p>Ask anything about your indexed documents</p>
          </div>
        )}

        {messages.map((msg) => (
          <div key={msg.id} className={`message ${msg.role}`}>
            <div className="message-avatar">
              {msg.role === "user" ? "U" : "AI"}
            </div>
            <div className="message-body">
              <div className={`message-bubble${msg.streaming ? " typing-cursor" : ""}`}>
                {msg.role === "assistant"
                  ? <ReactMarkdown>{msg.content}</ReactMarkdown>
                  : msg.content}
              </div>
              {msg.sources?.length > 0 && (
                <div className="message-sources">
                  {msg.sources.map((src, i) => (
                    <CitationChip key={i} source={src} />
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}

        <div ref={bottomRef} />
      </div>

      <div className="chat-input-area">
        <div className="chat-input-toolbar">
          <button
            className={`search-toggle${searchFiles ? " active" : ""}`}
            onClick={() => setSearchFiles((v) => !v)}
            title={searchFiles ? "Searching your files — click to use general AI only" : "General AI mode — click to search your files"}
          >
            {searchFiles ? "📂 My Files" : "💬 General"}
          </button>
        </div>
        <div className="chat-input-row">
          <textarea
            ref={textareaRef}
            className="chat-textarea"
            value={input}
            onChange={(e) => { setInput(e.target.value); autoResize(e); }}
            onKeyDown={handleKeyDown}
            placeholder="Ask Gurber a question..."
            rows={1}
            disabled={streaming}
          />
          <button className="send-btn" onClick={sendMessage} disabled={!input.trim() || streaming}>
            {streaming ? "…" : "⏎"}
          </button>
        </div>
      </div>
    </div>
  );
}

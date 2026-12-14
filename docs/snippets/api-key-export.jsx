// Fills the "export BROWSER_USE_API_KEY=..." line with the reader's own key.
//
// Local only: the key is pasted once and kept in this browser's localStorage on
// docs.browser-use.com. It is never sent anywhere. ph-no-capture and
// data-dd-privacy keep it out of analytics and session replay, and the page
// shows only its first and last characters. The children (the plain code
// block) are what readers without a saved key, and the Markdown export, see.
export const ApiKeyExport = ({ children }) => {
  const storageKey = "bu-docs-api-key";
  const [key, setKey] = useState("");
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    try {
      setKey(window.localStorage.getItem(storageKey) || "");
    } catch {}
  }, []);

  const save = () => {
    const value = draft.trim();
    if (!/^bu_[A-Za-z0-9_-]{8,}$/.test(value)) return;
    try {
      window.localStorage.setItem(storageKey, value);
    } catch {}
    setKey(value);
    setDraft("");
    setEditing(false);
  };

  const forget = () => {
    try {
      window.localStorage.removeItem(storageKey);
    } catch {}
    setKey("");
  };

  const copy = () => {
    navigator.clipboard
      .writeText(`export BROWSER_USE_API_KEY=${key}`)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  };

  const masked = key ? `${key.slice(0, 6)}…${key.slice(-4)}` : "";
  const button =
    "text-xs text-zinc-950/60 hover:text-zinc-950 dark:text-white/60 dark:hover:text-white";

  return (
    <div className="ph-no-capture" data-dd-privacy="hidden">
      {key ? (
        <div className="not-prose my-4 rounded-xl border border-zinc-950/10 dark:border-white/10 px-4 py-3 font-mono text-sm flex items-center justify-between gap-3">
          <code className="truncate">export BROWSER_USE_API_KEY={masked}</code>
          <span className="flex gap-3 shrink-0">
            <button type="button" className={button} onClick={copy}>
              {copied ? "Copied" : "Copy"}
            </button>
            <button type="button" className={button} onClick={forget}>
              Forget key
            </button>
          </span>
        </div>
      ) : (
        children
      )}
      {!key && (
        <div className="not-prose -mt-2 mb-4 text-xs text-zinc-950/60 dark:text-white/60">
          {editing ? (
            <span className="flex items-center gap-2">
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                placeholder="bu_..."
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && save()}
                className="ph-no-capture font-mono rounded-md border border-zinc-950/10 dark:border-white/10 bg-transparent px-2 py-1 w-64"
              />
              <button type="button" className={button} onClick={save}>
                Save in this browser
              </button>
            </span>
          ) : (
            <button type="button" className={button} onClick={() => setEditing(true)}>
              Paste your key once to fill this line. It stays in this browser.
            </button>
          )}
        </div>
      )}
    </div>
  );
};

import { useCallback, useEffect, useRef, useState } from "react";
import {
  checkHealth,
  getDocumentResults,
  getExtractionRun,
  listDocuments,
  normalizeFields,
  uploadDocument,
} from "./api.js";

const FIELD_LABELS = {
  parties: "Contracting Parties",
  agreement_date: "Agreement Date",
  effective_date: "Effective Date",
  expiration_date: "Expiration Date",
  governing_law: "Governing Law",
};

const MAX_SIZE_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".docx"];

const STATUS_BADGE = {
  extracted: { label: "Extracted", className: "badge-success" },
  needs_review: { label: "Multiple / Review", className: "badge-warn" },
  not_found: { label: "Not Found", className: "badge-muted" },
  completed: { label: "Completed", className: "badge-success" },
  partial: { label: "Partial", className: "badge-warn" },
  uploaded: { label: "Uploaded", className: "badge-muted" },
};

function formatDuration(seconds) {
  if (typeof seconds !== "number") return "—";
  return `${seconds.toFixed(2)}s`;
}

export default function App() {
  const [apiKey, setApiKey] = useState(
    () => sessionStorage.getItem("doc_intel_api_key") || ""
  );
  const [health, setHealth] = useState({ state: "checking", detail: "" });
  const [documents, setDocuments] = useState([]);
  const [loadingDocs, setLoadingDocs] = useState(false);

  const [selectedFile, setSelectedFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [errorBanner, setErrorBanner] = useState("");
  const [infoBanner, setInfoBanner] = useState("");

  const [activeExtraction, setActiveExtraction] = useState(null);
  const fileInputRef = useRef(null);

  const handleApiKeyChange = (value) => {
    setApiKey(value);
    if (value.trim()) {
      sessionStorage.setItem("doc_intel_api_key", value.trim());
    } else {
      sessionStorage.removeItem("doc_intel_api_key");
    }
  };

  const refreshHealth = useCallback(async () => {
    try {
      const res = await checkHealth();
      setHealth({
        state: res.status === "healthy" ? "healthy" : "unhealthy",
        detail: res.database || "ok",
      });
    } catch (err) {
      setHealth({ state: "unhealthy", detail: err.message });
    }
  }, []);

  const refreshDocuments = useCallback(async () => {
    setLoadingDocs(true);
    try {
      const res = await listDocuments(apiKey, 20, 0);
      setDocuments(res.documents || []);
    } catch (err) {
      if (err.status === 401) {
        setErrorBanner(
          "API key required or invalid. Enter your X-API-Key above to access documents."
        );
      }
    } finally {
      setLoadingDocs(false);
    }
  }, [apiKey]);

  useEffect(() => {
    refreshHealth();
    refreshDocuments();
  }, [refreshHealth, refreshDocuments]);

  const validateSelectedFile = (file) => {
    if (!file) return "Please choose a PDF or DOCX file.";
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      return "Unsupported file type. Only .pdf and .docx files are allowed.";
    }
    if (file.size === 0) {
      return "The selected file is empty (0 bytes).";
    }
    if (file.size > MAX_SIZE_BYTES) {
      return "File exceeds the 20 MB upload limit.";
    }
    return "";
  };

  const onFilePick = (file) => {
    setErrorBanner("");
    setInfoBanner("");
    const validationError = validateSelectedFile(file);
    if (validationError) {
      setSelectedFile(null);
      setErrorBanner(validationError);
      return;
    }
    setSelectedFile(file);
  };

  const loadDocumentById = async (doc) => {
    setErrorBanner("");
    setInfoBanner("");
    try {
      const resultsRes = await getDocumentResults(doc.document_id, apiKey);
      let runMeta = null;
      if (resultsRes.run_id) {
        try {
          runMeta = await getExtractionRun(resultsRes.run_id, apiKey);
        } catch {
          runMeta = null;
        }
      }

      setActiveExtraction({
        filename: doc.filename,
        document_id: doc.document_id,
        run_id: resultsRes.run_id,
        status: runMeta?.run_status || doc.status,
        is_duplicate: false,
        total_chunks: runMeta?.total_chunks ?? doc.total_chunks,
        successful_chunks: runMeta?.successful_chunks ?? doc.successful_chunks,
        failed_chunks: runMeta?.failed_chunks ?? doc.failed_chunks,
        fields: normalizeFields(
          runMeta?.result?.fields || resultsRes.fields
        ),
        performance: null,
      });
    } catch (err) {
      setErrorBanner(err.message);
    }
  };

  const handleUpload = async (event) => {
    event.preventDefault();
    if (!selectedFile) return;

    setUploading(true);
    setErrorBanner("");
    setInfoBanner("");

    try {
      const data = await uploadDocument(selectedFile, apiKey);

      if (data.is_duplicate) {
        setInfoBanner(
          "This document was already processed earlier. Showing saved extraction results."
        );
        await loadDocumentById({
          document_id: data.document_id,
          filename: selectedFile.name,
          status: data.status,
        });
      } else {
        setActiveExtraction({
          filename: data.filename || selectedFile.name,
          document_id: data.document_id,
          run_id: data.run_id,
          status: data.status,
          is_duplicate: false,
          total_chunks: data.total_chunks,
          successful_chunks: data.successful_chunks,
          failed_chunks: data.failed_chunks,
          fields: normalizeFields(data.fields),
          performance: data.performance || null,
        });
        setSelectedFile(null);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }

      await refreshDocuments();
    } catch (err) {
      setErrorBanner(err.message);
    } finally {
      setUploading(false);
    }
  };

  const normalizedFields = activeExtraction?.fields || null;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">DI</div>
          <div>
            <h1>Document Intelligence</h1>
            <p className="subtitle">
              Contract Extraction &amp; Evidence Verification
            </p>
          </div>
        </div>

        <div className="topbar-controls">
          <div className="api-key-box">
            <label htmlFor="api-key-input">API Key</label>
            <input
              id="api-key-input"
              type="password"
              placeholder="Optional X-API-Key"
              value={apiKey}
              onChange={(e) => handleApiKeyChange(e.target.value)}
            />
          </div>

          <button
            type="button"
            className={`health-pill health-${health.state}`}
            onClick={refreshHealth}
            title="Click to re-check backend health"
          >
            <span className="dot" />
            {health.state === "healthy"
              ? "API & DB Healthy"
              : health.state === "checking"
              ? "Checking API..."
              : "API Offline"}
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="alert alert-error" role="alert">
          <span>{errorBanner}</span>
          <button type="button" onClick={() => setErrorBanner("")}>
            Dismiss
          </button>
        </div>
      )}

      {infoBanner && (
        <div className="alert alert-info" role="status">
          <span>{infoBanner}</span>
          <button type="button" onClick={() => setInfoBanner("")}>
            Dismiss
          </button>
        </div>
      )}

      <main className="workspace-grid">
        <section className="sidebar-column">
          <div className="card">
            <h2>Upload Contract</h2>
            <p className="muted">
              Upload a PDF or DOCX contract (max 20 MB) to extract parties,
              dates, and governing law.
            </p>

            <form onSubmit={handleUpload}>
              <div
                className={`dropzone ${isDragging ? "dropzone-active" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  if (e.dataTransfer.files?.[0]) {
                    onFilePick(e.dataTransfer.files[0]);
                  }
                }}
                onClick={() => fileInputRef.current?.click()}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx"
                  hidden
                  onChange={(e) => {
                    if (e.target.files?.[0]) onFilePick(e.target.files[0]);
                  }}
                />
                {selectedFile ? (
                  <div className="selected-file">
                    <strong>{selectedFile.name}</strong>
                    <span>
                      {(selectedFile.size / 1024).toFixed(1)} KB — ready to
                      extract
                    </span>
                  </div>
                ) : (
                  <div className="dropzone-prompt">
                    <strong>Drop PDF or DOCX here</strong>
                    <span>or click to browse files</span>
                  </div>
                )}
              </div>

              <button
                type="submit"
                className="btn-primary"
                disabled={!selectedFile || uploading}
              >
                {uploading ? "Extracting with Gemini..." : "Upload & Extract"}
              </button>
            </form>
          </div>

          <div className="card">
            <div className="card-header-row">
              <h2>Recent Documents</h2>
              <button
                type="button"
                className="btn-ghost"
                onClick={refreshDocuments}
                disabled={loadingDocs}
              >
                {loadingDocs ? "Refreshing..." : "Refresh"}
              </button>
            </div>

            {documents.length === 0 ? (
              <p className="muted empty-state">
                No documents stored in DuckDB yet.
              </p>
            ) : (
              <ul className="doc-list">
                {documents.map((doc) => {
                  const badge =
                    STATUS_BADGE[doc.status] || STATUS_BADGE.uploaded;
                  const isActive =
                    activeExtraction?.document_id === doc.document_id;
                  return (
                    <li key={doc.document_id}>
                      <button
                        type="button"
                        className={`doc-item ${isActive ? "doc-item-active" : ""}`}
                        onClick={() => loadDocumentById(doc)}
                      >
                        <div className="doc-item-top">
                          <span className="doc-name" title={doc.filename}>
                            {doc.filename}
                          </span>
                          <span className={`badge ${badge.className}`}>
                            {badge.label}
                          </span>
                        </div>
                        <div className="doc-meta">
                          <span>
                            Chunks: {doc.successful_chunks ?? 0}/
                            {doc.total_chunks ?? 0}
                          </span>
                          {doc.created_at && (
                            <span>
                              {new Date(doc.created_at).toLocaleDateString()}
                            </span>
                          )}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </section>

        <section className="results-column">
          {!activeExtraction ? (
            <div className="card empty-viewer">
              <h2>Extraction Results</h2>
              <p className="muted">
                Upload a contract or select a recent document on the left to
                inspect extracted fields and verbatim page evidence.
              </p>
            </div>
          ) : (
            <div className="results-stack">
              <div className="card summary-card">
                <div className="summary-header">
                  <div>
                    <h2>{activeExtraction.filename}</h2>
                    <p className="muted mono">
                      Doc ID: {activeExtraction.document_id}
                      {activeExtraction.run_id
                        ? ` · Run: ${activeExtraction.run_id}`
                        : ""}
                    </p>
                  </div>
                  <span
                    className={`badge ${
                      (STATUS_BADGE[activeExtraction.status] ||
                        STATUS_BADGE.completed).className
                    }`}
                  >
                    {(STATUS_BADGE[activeExtraction.status] ||
                      STATUS_BADGE.completed).label}
                  </span>
                </div>

                <div className="stats-row">
                  <div className="stat-box">
                    <span className="stat-label">Chunks</span>
                    <strong>
                      {activeExtraction.successful_chunks ?? 0} /{" "}
                      {activeExtraction.total_chunks ?? 0}
                    </strong>
                  </div>
                  <div className="stat-box">
                    <span className="stat-label">Failed Chunks</span>
                    <strong>{activeExtraction.failed_chunks ?? 0}</strong>
                  </div>
                  {activeExtraction.performance && (
                    <>
                      <div className="stat-box">
                        <span className="stat-label">Parsing</span>
                        <strong>
                          {formatDuration(
                            activeExtraction.performance.document_parsing
                          )}
                        </strong>
                      </div>
                      <div className="stat-box">
                        <span className="stat-label">Gemini</span>
                        <strong>
                          {formatDuration(
                            activeExtraction.performance.gemini_extraction
                          )}
                        </strong>
                      </div>
                      <div className="stat-box">
                        <span className="stat-label">Total</span>
                        <strong>
                          {formatDuration(
                            activeExtraction.performance.total_processing
                          )}
                        </strong>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <div className="fields-grid">
                {Object.entries(FIELD_LABELS).map(([key, label]) => {
                  const field = normalizedFields[key] || {
                    status: "not_found",
                    items: [],
                  };
                  const badge =
                    STATUS_BADGE[field.status] || STATUS_BADGE.not_found;

                  return (
                    <article key={key} className="card field-card">
                      <div className="field-header">
                        <h3>{label}</h3>
                        <span className={`badge ${badge.className}`}>
                          {badge.label}
                        </span>
                      </div>

                      {field.items.length === 0 ? (
                        <p className="muted">
                          No supported value found in contract.
                        </p>
                      ) : (
                        <div className="candidates-list">
                          {field.items.map((item, idx) => (
                            <div key={idx} className="candidate-item">
                              <div className="candidate-top">
                                <p className="candidate-value">{item.value}</p>
                                {item.page_number != null && (
                                  <span className="page-pill">
                                    Page {item.page_number}
                                  </span>
                                )}
                              </div>
                              {item.evidence && (
                                <blockquote className="evidence-quote">
                                  “{item.evidence}”
                                </blockquote>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

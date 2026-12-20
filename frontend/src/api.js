const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function parseErrorMessage(response) {
  try {
    const body = await response.json();
    if (body && body.detail) {
      return typeof body.detail === "string"
        ? body.detail
        : JSON.stringify(body.detail);
    }
  } catch {
    // Ignore non-JSON error responses
  }
  return `Request failed with status ${response.status}`;
}

export async function checkHealth() {
  const response = await fetch(`${API_BASE}/health`);
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json();
}

export async function listDocuments(limit = 20, offset = 0) {
  const response = await fetch(
    `${API_BASE}/api/v1/documents/?limit=${limit}&offset=${offset}`
  );
  if (!response.ok) {
    const err = new Error(await parseErrorMessage(response));
    err.status = response.status;
    throw err;
  }
  return response.json();
}

export async function uploadDocument(file) {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_BASE}/api/v1/documents/upload`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const err = new Error(await parseErrorMessage(response));
    err.status = response.status;
    throw err;
  }
  return response.json();
}

export async function getDocumentResults(documentId) {
  const response = await fetch(
    `${API_BASE}/api/v1/documents/${encodeURIComponent(documentId)}/results`
  );
  if (!response.ok) {
    const err = new Error(await parseErrorMessage(response));
    err.status = response.status;
    throw err;
  }
  return response.json();
}

export async function getExtractionRun(runId) {
  const response = await fetch(
    `${API_BASE}/api/v1/extractions/${encodeURIComponent(runId)}`
  );
  if (!response.ok) {
    const err = new Error(await parseErrorMessage(response));
    err.status = response.status;
    throw err;
  }
  return response.json();
}

/**
 * Normalize either upload response (`fields` dict) or `/results` response
 * (flat `extracted_fields` rows) into `{ [fieldName]: { status, items } }`.
 */
export function normalizeFields(fieldsData) {
  const fieldOrder = [
    "parties",
    "agreement_date",
    "effective_date",
    "expiration_date",
    "governing_law",
  ];

  const normalized = {};
  for (const name of fieldOrder) {
    normalized[name] = { status: "not_found", items: [] };
  }

  if (!fieldsData) return normalized;

  if (Array.isArray(fieldsData)) {
    for (const row of fieldsData) {
      const name = row.field_name;
      if (!normalized[name]) {
        normalized[name] = { status: row.status || "not_found", items: [] };
      }
      normalized[name].status = row.status || normalized[name].status;
      if (row.value) {
        normalized[name].items.push({
          value: row.value,
          evidence: row.evidence,
          page_number: row.page_number,
          chunk_number: row.chunk_number,
        });
      }
    }
    return normalized;
  }

  for (const [name, field] of Object.entries(fieldsData)) {
    if (!field || typeof field !== "object") continue;
    const status = field.status || "not_found";
    let items = [];
    if (status === "extracted" && field.result) {
      items = [field.result];
    } else if (status === "needs_review" && Array.isArray(field.candidates)) {
      items = field.candidates;
    }
    normalized[name] = { status, items };
  }

  return normalized;
}

/**
 * Resume Intelligence Engine service.
 * Native CV/JD parsing, matching, optimization, ATS-friendly builder,
 * cover letters, and document workspace.
 */
import { API_CONFIG } from '../config/environment';
import { authService } from './auth';
import { GENERIC_ERROR, GENERIC_NETWORK_ERROR, isNetworkError, userError } from '../utils/errors';

const BASE = `${API_CONFIG.BASE_URL}/resume-intelligence`;

function authHeaders() {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function refreshAccessToken() {
  return authService.refreshSession();
}

async function request(path, { method = 'GET', body, formData, signal } = {}, retryAuth = true) {
  const config = { method, signal, credentials: 'include', headers: { ...authHeaders() } };
  if (formData) {
    config.body = formData;
  } else if (body !== undefined) {
    config.headers['Content-Type'] = 'application/json';
    config.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${BASE}${path}`, config);
  } catch (error) {
    if (isNetworkError(error)) throw userError(GENERIC_NETWORK_ERROR, { code: 'NETWORK_ERROR', details: error });
    throw error;
  }

  if (response.status === 401 && retryAuth && (await refreshAccessToken())) {
    return request(path, { method, body, formData, signal }, false);
  }

  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const msg = data?.error || data?.message;
    const error = userError((response.status >= 400 && response.status < 500 && msg) || GENERIC_ERROR, {
      status: response.status,
      code: data?.code || data?.error?.code,
      details: data?.details || data?.error?.details,
    });
    error.data = data;
    throw error;
  }
  return data;
}

function downloadBlob(blob, filename) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

async function download(path, filename, { method = 'GET', body } = {}) {
  const config = {
    method,
    credentials: 'include',
    headers: { ...authHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
  };
  if (body) config.body = JSON.stringify(body);
  let response;
  try {
    response = await fetch(`${BASE}${path}`, config);
  } catch (error) {
    if (isNetworkError(error)) throw userError(GENERIC_NETWORK_ERROR, { code: 'NETWORK_ERROR', details: error });
    throw error;
  }
  if (response.status === 401 && (await refreshAccessToken())) {
    return download(path, filename, { method, body });
  }
  if (!response.ok) {
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    const msg = data?.error || data?.message;
    throw userError((response.status >= 400 && response.status < 500 && msg) || GENERIC_ERROR, { status: response.status, data });
  }
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = disposition.match(/filename="?([^";]+)"?/i);
  downloadBlob(blob, match?.[1] || filename);
  return { ok: true, filename: match?.[1] || filename };
}

function qs(params = {}) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  });
  const s = q.toString();
  return s ? `?${s}` : '';
}

export const resumeIntelligenceService = {
  // Templates / usage / workspace
  getTemplates: () => request('/templates'),
  getUsage: () => request('/usage'),
  getWorkspace: () => request('/workspace/summary'),

  // Documents
  listDocuments: (params = {}) => request(`/documents${qs(params)}`),
  getDocument: (id, version) => request(`/documents/${id}${version ? `?version=${encodeURIComponent(version)}` : ''}`),
  createDocument: (body) => request('/documents', { method: 'POST', body }),
  updateDocument: (id, body) => request(`/documents/${id}`, { method: 'PUT', body }),
  patchDocument: (id, body) => request(`/documents/${id}`, { method: 'PATCH', body }),
  deleteDocument: (id) => request(`/documents/${id}`, { method: 'DELETE' }),
  restoreDocument: (id) => request(`/documents/${id}/restore`, { method: 'POST' }),
  duplicateDocument: (id, body = {}) => request(`/documents/${id}/duplicate`, { method: 'POST', body }),
  getVersions: (id) => request(`/documents/${id}/versions`),
  saveVersion: (id, body = {}) => request(`/documents/${id}/versions`, { method: 'POST', body }),
  getVersion: (id, versionId) => request(`/documents/${id}/versions/${versionId}`),
  restoreVersion: (id, versionId) => request(`/documents/${id}/versions/${versionId}/restore`, { method: 'POST' }),
  runAtsCheck: (id) => request(`/documents/${id}/ats-check`, { method: 'POST' }),
  tailorDocument: (id, body) => request('/documents', { method: 'POST', body: { source: 'TAILORED', resume_document_id: Number(id), ...body } }),
  saveAsVersion: (id, body = {}) => request(`/documents/${id}/versions`, { method: 'POST', body: { note: body.note || body.change_note || 'Saved version', ...body } }),
  importTalentPassport: (body = {}) => request('/documents', { method: 'POST', body: { source: 'TALENT_PASSPORT', ...body } }),

  // Uploads / parsing
  uploadResume: (file, { preview = false, save = true, name, template_key } = {}) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('preview', String(preview));
    formData.append('save', String(save));
    if (name) formData.append('name', name);
    if (template_key) formData.append('template_key', template_key);
    return request('/resumes/upload', { method: 'POST', formData });
  },
  updateParsedResume: (documentId, body) => request(`/resumes/parsed/${documentId}`, { method: 'PATCH', body }),
  previewUpload: (uploadId, download = false) => `${BASE}/resumes/uploads/${uploadId}/preview${download ? '?download=1' : ''}`,

  // Job snapshots
  listJobs: (params = {}) => request(`/jobs/snapshots${qs(params)}`),
  createJobSnapshot: async (body = {}) => {
    if (body.file) {
      const formData = new FormData();
      formData.append('file', body.file);
      ['title','company','location','source_type','source_url','opportunity_kind','opportunity_ref_id','notes'].forEach((k) => {
        if (body[k] !== undefined && body[k] !== null && body[k] !== '') formData.append(k, body[k]);
      });
      return request('/jobs/snapshot', { method: 'POST', formData });
    }
    return request('/jobs/snapshot', { method: 'POST', body });
  },
  getJob: (id) => request(`/jobs/snapshots/${id}`),
  updateJob: (id, body) => request(`/jobs/snapshots/${id}`, { method: 'PATCH', body }),
  confirmJob: (id, body = {}) => request(`/jobs/snapshots/${id}/confirm`, { method: 'POST', body }),
  searchOpportunities: (q, limit = 8) => request(`/opportunities/search${qs({ q, limit })}`),

  // Matching
  createMatch: (body) => request('/match-reports', { method: 'POST', body }),
  previewMatch: (body) => request('/match-reports/preview', { method: 'POST', body }),
  listMatches: (params = {}) => request(`/match-reports${qs(params)}`),
  getMatch: (id) => request(`/match-reports/${id}`),
  deleteMatch: (id) => request(`/match-reports/${id}`, { method: 'DELETE' }),

  // Optimization
  createOptimization: (body) => request('/optimizations', { method: 'POST', body }),
  listOptimizations: (params = {}) => request(`/optimizations${qs(params)}`),
  getOptimization: (id) => request(`/optimizations/${id}`),
  generateOptimizationProposals: (id, body = {}) => request(`/optimizations/${id}/proposals`, { method: 'POST', body }),
  decideOptimization: (id, body) => {
    const proposalId = body.proposal_id || body.proposalId;
    const action = body.action === 'accept' ? 'accept' : body.action === 'reject' ? 'reject' : body.action;
    return request(`/optimizations/${id}/proposals/${proposalId}/${action}`, { method: 'POST', body: {} });
  },
  manualOptimization: (id, body) => request(`/optimizations/${id}/manual-edit`, { method: 'POST', body }),
  recalcOptimization: (id, body = {}) => request(`/optimizations/${id}/recalculate`, { method: 'POST', body }),
  commitOptimization: (id, body = {}) => request(`/optimizations/${id}/commit`, { method: 'POST', body }),

  // Cover letters
  listCoverLetters: () => request('/cover-letters'),
  getCoverLetter: (id) => request(`/cover-letters/${id}`),
  createCoverLetter: (body) => request('/cover-letters', { method: 'POST', body }),
  updateCoverLetter: (id, body) => {
    const content = typeof body?.content === 'string'
      ? { body: { text: body.content } }
      : body?.content;
    return request(`/cover-letters/${id}`, { method: 'PUT', body: { ...body, ...(content ? { content } : {}) } });
  },
  saveCoverLetter: (id, body = {}) => request(`/cover-letters/${id}/save`, { method: 'POST', body }),
  rewriteCoverLetter: (id, body) => request(`/cover-letters/${id}/rewrite`, { method: 'POST', body }),
  // Cover letter versions use document version endpoints (cover letter is a document)
  getCoverLetterVersions: (id) => request(`/documents/${id}/versions`),
  restoreCoverLetterVersion: (id, versionId) => request(`/documents/${id}/versions/${versionId}/restore`, { method: 'POST' }),

  // Exports (all documents, including cover letters)
  exportDocument: (id, format = 'pdf', mode = 'download') => {
    if (mode === 'download') return download(`/documents/${id}/export?format=${encodeURIComponent(format)}`, `resume.${format}`);
    return request(`/documents/${id}/export?format=${encodeURIComponent(format)}`);
  },
  exportCoverLetter: (id, format = 'pdf') => download(`/documents/${id}/export?format=${encodeURIComponent(format)}`, `cover-letter.${format}`),

  // Agent
  agentCommand: (body) => request('/agent/command', { method: 'POST', body }),
  getAgentContext: (conversationId) => request(`/agent/context${conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ''}`),
  updateAgentContext: (body) => request('/agent/context', { method: 'PUT', body }),
};

// Career platform API client. Kept separate from the legacy api.js so new
// endpoints can expose HTTP status codes and validation details to the UI.
import config from '../config/environment.js';
import {
  GENERIC_ERROR,
  GENERIC_NETWORK_ERROR,
  isNetworkError,
  userError,
} from '../utils/errors';

const BASE_URL = config.API.BASE_URL || '/api';

function authHeaders() {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      credentials: 'include',
      headers: {
        Accept: 'application/json',
        ...(body && !isForm ? { 'Content-Type': 'application/json' } : {}),
        ...authHeaders(),
        ...headers,
      },
      body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch (error) {
    // Transport-level failure (offline, DNS, unreachable host). Hide details.
    if (isNetworkError(error)) {
      throw userError(GENERIC_NETWORK_ERROR, { code: 'NETWORK_ERROR', details: error });
    }
    throw error;
  }

  const text = await response.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    // Non-JSON body: keep the raw text out of the user-facing message.
    data = {};
  }

  if (!response.ok) {
    // Preserve intentional backend copy on 4xx; collapse server faults and
    // missing messages into a generic note.
    const isClientError = response.status >= 400 && response.status < 500;
    const businessMessage = isClientError ? (data?.message || data?.error) : null;
    const error = userError(businessMessage || GENERIC_ERROR, { status: response.status });
    error.data = data;
    throw error;
  }
  return data;
}

function query(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '' || value === 'all') return;
    search.set(key, Array.isArray(value) ? value.join(',') : value);
  });
  const result = search.toString();
  return result ? `?${result}` : '';
}

export const careerApi = {
  // Discovery
  getTypes: () => request('/opportunities/types'),
  discover: (params) => request(`/opportunities${query(params)}`),
  getOpportunity: (kind, id) => request(`/opportunities/${kind}/${id}`),
  saveOpportunity: (kind, id) => request(`/opportunities/${kind}/${id}/save`, { method: 'POST' }),
  unsaveOpportunity: (kind, id) => request(`/opportunities/${kind}/${id}/save`, { method: 'DELETE' }),
  getSaved: () => request('/opportunities/saved'),
  reportOpportunity: (kind, id, body) => request(`/opportunities/${kind}/${id}/report`, { method: 'POST', body }),

  // Matching & preferences
  getCriteria: () => request('/career/matching/criteria'),
  getMatches: (limit = 24) => request(`/career/matches?limit=${limit}`),
  getMatch: (kind, id) => request(`/career/matches/${kind}/${id}`),
  refreshMatch: (kind, id) => request(`/career/matches/${kind}/${id}/refresh`, { method: 'POST' }),
  getPreferences: () => request('/career/preferences'),
  updatePreferences: (body) => request('/career/preferences', { method: 'PUT', body }),
  getDashboard: () => request('/career/dashboard'),

  // Evidence & development
  getSkillGaps: () => request('/career/skill-gaps'),
  getEvidence: () => request('/career/evidence'),
  addEvidence: (body) => request('/career/evidence', { method: 'POST', body }),
  deleteEvidence: (id) => request(`/career/evidence/${id}`, { method: 'DELETE' }),

  // Documents
  getDocuments: (params) => request(`/career/documents${query(params)}`),
  getDocument: (id) => request(`/career/documents/${id}`),
  generateDocument: (body) => request('/career/documents/generate', { method: 'POST', body }),
  updateDocument: (id, body) => request(`/career/documents/${id}`, { method: 'PUT', body }),
  approveDocument: (id) => request(`/career/documents/${id}/approve`, { method: 'POST' }),
  archiveDocument: (id) => request(`/career/documents/${id}`, { method: 'DELETE' }),

  // Applications
  getApplications: (params) => request(`/career/applications${query(params)}`),
  getApplicationStats: () => request('/career/applications/stats'),
  getApplication: (kind, id) => request(`/career/applications/${kind}/${id}`),
  saveDraft: (kind, refId, body) => request(`/career/applications/${kind}/${refId}/draft`, { method: 'POST', body }),
  submitApplication: (kind, refId, body = {}) => request(`/career/applications/${kind}/${refId}/submit`, { method: 'POST', body }),
  recordExternalSubmission: (kind, refId, body) => request(`/career/applications/${kind}/${refId}/external-submission`, { method: 'POST', body }),
  trackExternalApplyClick: (kind, refId) => request(`/career/opportunities/${kind}/${refId}/track-external-click`, { method: 'POST', body: {} }),
  withdrawApplication: (kind, id, reason) => request(`/career/applications/${kind}/${id}/withdraw`, { method: 'POST', body: { reason } }),
  updateApplicationStatus: (kind, id, status, note) => request(`/career/applications/${kind}/${id}/status`, { method: 'PUT', body: { status, note } }),

  // Employer
  getEmployerApplications: (params) => request(`/career/employer/applications${query(params)}`),
  updateEmployerApplication: (id, status, note) => request(`/career/employer/applications/${id}/status`, { method: 'PUT', body: { status, note } }),
  aiDraftOpportunity: (body) => request('/career/opportunities/ai-draft', { method: 'POST', body }),
  createOpportunity: (body) => request('/career/opportunities', { method: 'POST', body }),
  updateOpportunity: (id, body, kind = 'job') => request(`/career/opportunities/${id}${kind === 'scholarship' ? '?kind=scholarship' : ''}`, { method: 'PUT', body }),
  // `kind` must travel with the id: job and scholarship ids are independent
  // sequences, so without it a scholarship action would hit the job branch.
  setOpportunityStatus: (id, status, kind = 'job') => request(
    `/career/opportunities/${id}${kind === 'scholarship' ? '?kind=scholarship' : ''}`,
    { method: 'PUT', body: { status, kind } },
  ),
  getMyOpportunities: () => request('/career/opportunities/mine'),
  getMyOpportunity: (id, kind = 'job') => request(`/career/opportunities/mine/${id}${kind === 'scholarship' ? '?kind=scholarship' : ''}`),

  // Admin category management (opportunity types themselves are code-managed)
  getJobCategories: () => request('/job-categories'),
  createJobCategory: (body) => request('/job-categories', { method: 'POST', body }),
  updateJobCategory: (id, body) => request(`/job-categories/${id}`, { method: 'PUT', body }),
  deleteJobCategory: (id) => request(`/job-categories/${id}`, { method: 'DELETE' }),
  getScholarshipCategories: () => request('/scholarship-categories'),
  createScholarshipCategory: (body) => request('/scholarship-categories', { method: 'POST', body }),
  updateScholarshipCategory: (id, body) => request(`/scholarship-categories/${id}`, { method: 'PUT', body }),
  deleteScholarshipCategory: (id) => request(`/scholarship-categories/${id}`, { method: 'DELETE' }),
  adminOpportunityQueue: () => request('/career/opportunities/admin/queue'),
  adminSetOpportunityStatus: (kind, id, status, note) => request(`/career/opportunities/admin/${kind}/${id}/status`, { method: 'PUT', body: { status, note } }),

  // Agent
  getAgentCapabilities: () => request('/career/agent/capabilities'),
  getConversations: () => request('/career/agent/conversations'),
  createConversation: (body = {}) => request('/career/agent/conversations', { method: 'POST', body }),
  getConversation: (id) => request(`/career/agent/conversations/${id}`),
  archiveConversation: (id) => request(`/career/agent/conversations/${id}`, { method: 'DELETE' }),
  sendAgentMessage: (id, message, context) => request(`/career/agent/conversations/${id}/messages`, {
    method: 'POST',
    body: { message, context },
  }),
  decideAgentAction: (id, decision) => request(`/career/agent/actions/${id}/confirm`, {
    method: 'POST',
    body: { decision },
  }),

  // Profile (existing backend service)
  getProfile: () => request('/auth/profile'),
  updateProfile: (body) => request('/auth/profile', { method: 'PUT', body }),
  changePassword: (body) => request('/auth/change-password', { method: 'POST', body }),

  // Notifications (existing backend service)
  getNotifications: (params = {}) => request(`/notifications${query(params)}`),
  markNotificationRead: (id) => request(`/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () => request('/notifications/mark-all-read', { method: 'POST' }),
  getNotificationPreferences: () => request('/enhanced-notifications/notification-preferences'),
  updateNotificationPreferences: (body) => request('/enhanced-notifications/notification-preferences', { method: 'PUT', body }),
};

export async function downloadCareerDocument(document) {
  let response;
  try {
    response = await fetch(`${BASE_URL}/career/documents/${document.id}/download`, {
      headers: authHeaders(),
      credentials: 'include',
    });
  } catch (error) {
    if (isNetworkError(error)) {
      throw userError(GENERIC_NETWORK_ERROR, { code: 'NETWORK_ERROR', details: error });
    }
    throw error;
  }
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/pdf')) {
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = window.document.createElement('a');
    anchor.href = url;
    anchor.download = `${document.title || 'document'}.pdf`;
    window.document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    return { format: 'pdf' };
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const isClientError = response.status >= 400 && response.status < 500;
    const businessMessage = isClientError ? (data?.message || data?.error) : null;
    throw userError(businessMessage || GENERIC_ERROR, { status: response.status });
  }
  return { format: 'html', html: data.html, message: data.message };
}

export const OPPORTUNITY_TYPE_LABELS = {
  full_time_job: 'Full-time job',
  part_time_job: 'Part-time job',
  remote_job: 'Remote job',
  contract_job: 'Contract job',
  temporary_job: 'Temporary job',
  internship: 'Internship',
  graduate_program: 'Graduate programme',
  scholarship: 'Scholarship',
  fellowship: 'Fellowship',
  grant: 'Grant',
  competition: 'Competition',
  hackathon: 'Hackathon',
  volunteering: 'Volunteering',
  apprenticeship: 'Apprenticeship',
  freelance: 'Freelance',
  training: 'Professional training',
  entrepreneurship: 'Entrepreneurship',
  research: 'Research',
  mentorship: 'Mentorship',
  exchange_program: 'Exchange programme',
  award: 'Award',
  event: 'Event',
  tender: 'Tender / procurement',
  partnership: 'Partnership',
  other: 'Other opportunity',
};

// Categories grouped for compact filter UIs (Discover sidebar, admin lists).
export const OPPORTUNITY_TYPE_GROUPS = [
  {
    label: 'Work',
    values: ['full_time_job', 'part_time_job', 'remote_job', 'contract_job', 'temporary_job', 'internship', 'apprenticeship', 'graduate_program', 'freelance'],
  },
  {
    label: 'Study & funding',
    values: ['scholarship', 'fellowship', 'grant', 'research', 'mentorship', 'exchange_program'],
  },
  {
    label: 'Programmes & events',
    values: ['training', 'competition', 'hackathon', 'award', 'event', 'volunteering', 'entrepreneurship'],
  },
  {
    label: 'Organisational',
    values: ['tender', 'partnership', 'other'],
  },
];

export const ELIGIBILITY_LABELS = {
  eligible: 'Meets requirements',
  needs_confirmation: 'Needs confirmation',
  ineligible: 'Not eligible',
  unknown: 'Not evaluated',
};

export const APPLICATION_STATUS_LABELS = {
  draft: 'Draft',
  preparing: 'Preparing',
  ready_for_review: 'Ready for review',
  approved: 'Approved to send',
  submitted: 'Submitted',
  under_review: 'Under review',
  shortlisted: 'Shortlisted',
  interview: 'Interview',
  assessment: 'Assessment',
  offer: 'Offer',
  accepted: 'Accepted',
  rejected: 'Not selected',
  withdrawn: 'Withdrawn',
  archived: 'Archived',
  pending: 'Pending',
};

export function formatDate(value, options = {}) {
  if (!value) return 'Not set';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Not set';
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric', ...options });
}

export function deadlineLabel(item) {
  const days = item?.days_until_deadline;
  if (days === null || days === undefined) return 'No deadline listed';
  if (days <= 0) return 'Closes today';
  if (days === 1) return '1 day left';
  return `${days} days left`;
}

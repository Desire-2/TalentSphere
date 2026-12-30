// API service for AfriTech Opportunities backend connection
import config from '../config/environment.js';
import {
  GENERIC_ERROR,
  GENERIC_NETWORK_ERROR,
  isNetworkError,
  userError,
} from '../utils/errors';

// Environment-based configuration from centralized config
const API_BASE_URL = config.API.BASE_URL;
const APP_NAME = config.APP.NAME;
const APP_VERSION = config.APP.VERSION;
const APP_ENVIRONMENT = config.APP.ENVIRONMENT;
const ENABLE_DEBUG_LOGS = config.FEATURES.ENABLE_DEBUG_LOGS;
const ENABLE_API_LOGGING = config.FEATURES.ENABLE_API_LOGGING;
const AUTH_LIFECYCLE_ENDPOINTS = new Set([
  '/auth/login',
  '/auth/register',
  '/auth/logout',
  '/auth/verify-token',
  '/auth/refresh-token',
  '/auth/forgot-password',
  '/auth/verify-reset-token',
  '/auth/reset-password',
  '/auth/verify-email'
]);
const SESSION_AUTH_ERRORS = new Set([
  'Token is missing',
  'Invalid token',
  'Token has expired',
  'Account inactive',
  'Authentication error'
]);

const redactSensitiveData = (value) => {
  if (!value || typeof value !== 'object') return value;
  const redacted = Array.isArray(value) ? [...value] : { ...value };
  ['token', 'password', 'confirm_password', 'current_password', 'new_password'].forEach((key) => {
    if (key in redacted) redacted[key] = '[redacted]';
  });
  return redacted;
};

// Log environment configuration (only in development)
if (APP_ENVIRONMENT === 'development') {
  console.log('🌐 API Configuration:', {
    API_BASE_URL,
    APP_NAME,
    APP_VERSION,
    APP_ENVIRONMENT,
    ENABLE_DEBUG_LOGS,
    ENABLE_API_LOGGING
  });
} else {
  // Production: Log basic config to help debug deployment issues
  console.log('🌐 Production API Config:', {
    API_BASE_URL,
    APP_ENVIRONMENT
  });
}

class ApiService {
  constructor() {
    this.baseURL = API_BASE_URL;
    this.token = localStorage.getItem('token');
  }

  // Set authentication token
  setToken(token) {
    this.token = token;
    if (token) {
      localStorage.setItem('token', token);
    } else {
      localStorage.removeItem('token');
    }
  }

  // Get authentication headers
  getHeaders(includeJsonContentType = true) {
    // Always get fresh token from localStorage
    const token = localStorage.getItem('token');
    this.token = token;
    
    const headers = {};
    if (includeJsonContentType) {
      headers['Content-Type'] = 'application/json';
    }
    
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`;
      
      // Debug logging for production issues
      if (ENABLE_DEBUG_LOGS) {
      console.log('🔑 Token found and added to headers:', {
          tokenLength: this.token.length,
          hasAuthorization: !!headers.Authorization
        });
      }
    }
    
    return headers;
  }

  // Generic request method
  async request(endpoint, options = {}) {
    const url = `${this.baseURL}${endpoint}`;
    const {
      skipAuthFailure = false,
      retryAuth = true,
      headers: customHeaders = {},
      ...requestOptions
    } = options;
    const config = {
      ...requestOptions,
      mode: 'cors',
      credentials: 'include', // Important: Send cookies and auth headers with cross-origin requests
      headers: {
        ...this.getHeaders(
          typeof FormData === 'undefined' || !(requestOptions.body instanceof FormData)
        ),
        ...customHeaders
      },
    };

    if (ENABLE_API_LOGGING) {
      let bodyParsed = null;
      if (typeof requestOptions.body === 'string') {
        try {
          bodyParsed = JSON.parse(requestOptions.body);
        } catch {
          bodyParsed = requestOptions.body;
        }
      }

      const logHeaders = { ...config.headers };
      if (logHeaders.Authorization) {
        logHeaders.Authorization = 'Bearer [redacted]';
      }

      console.log('🌐 API Request:', {
        method: requestOptions.method || 'GET',
        url: url,
        headers: logHeaders,
        body: requestOptions.body || 'No body',
        bodyParsed: redactSensitiveData(bodyParsed)
      });
    }

    try {
      const response = await fetch(url, config);
      
      if (ENABLE_API_LOGGING) {
        console.log('🌐 Raw Response:', {
          status: response.status,
          ok: response.ok,
          headers: Object.fromEntries(response.headers.entries()),
          url: url
        });
      }

      let data;
      try {
        const responseText = await response.text();
        if (ENABLE_API_LOGGING) {
          console.log('🌐 Response text length:', responseText.length);
          console.log('🌐 Response preview:', responseText.substring(0, 200));
        }

        const trimmedText = responseText.trim();

        // A non-JSON body (HTML error page, plain text) means a server or proxy
        // misconfiguration. Surface a generic message and keep the raw body for
        // debugging only — never expose it to the UI.
        const looksLikeHtml =
          trimmedText.toLowerCase().startsWith('<!doctype') ||
          trimmedText.toLowerCase().startsWith('<html');
        const looksLikePlainText =
          trimmedText.length > 0 && !trimmedText.startsWith('{') && !trimmedText.startsWith('[');

        if (looksLikeHtml || looksLikePlainText) {
          if (ENABLE_DEBUG_LOGS) {
            console.error('❌ Server returned a non-JSON response', {
              status: response.status,
              url,
              preview: trimmedText.substring(0, 200)
            });
          }
          throw userError(GENERIC_ERROR, {
            status: response.status,
            details: trimmedText.substring(0, 500)
          });
        }

        // Only parse if there's content
        if (trimmedText.length > 0) {
          data = JSON.parse(responseText);
        } else {
          data = {};
        }
      } catch (jsonError) {
        // Re-throw the normalized server error as-is.
        if (jsonError.userSafe) throw jsonError;

        // The body was present but not valid JSON.
        if (ENABLE_DEBUG_LOGS) {
          console.error('❌ Failed to parse JSON response:', jsonError);
        }
        throw userError(GENERIC_ERROR, {
          status: response.status,
          details: jsonError
        });
      }

      if (ENABLE_API_LOGGING) {
        console.log('🌐 API Response:', {
          status: response.status,
          ok: response.ok,
          url: url,
          dataKeys: data ? Object.keys(data) : [],
          dataPreview: redactSensitiveData(data)
        });
      }

      if (!response.ok) {
        // Handle 401 Unauthorized - Session expired or invalid token
        const errorMsg = data.error || data.message || '';
        const isSessionAuthFailure =
          SESSION_AUTH_ERRORS.has(data.error) ||
          /token validation failed|authorization header is required|jwt/i.test(errorMsg);
        const shouldRecoverSession =
          response.status === 401 &&
          !skipAuthFailure &&
          !AUTH_LIFECYCLE_ENDPOINTS.has(endpoint) &&
          isSessionAuthFailure;

        if (shouldRecoverSession && retryAuth) {
          let refreshed = false;
          try {
            // authService owns the single-flight refresh request. Importing it
            // lazily avoids a module cycle because authService uses api too.
            const { authService } = await import('./auth.js');
            refreshed = await authService.refreshSession();
          } catch (refreshError) {
            // A failed refresh caused by a network/5xx outage is not proof
            // that the user's credentials are invalid. Keep the session and
            // let the next request/session check retry.
            if (refreshError?.code === 'NETWORK_ERROR' || refreshError?.status >= 500) {
              throw refreshError;
            }
          }

          if (refreshed) {
            return this.request(endpoint, {
              ...requestOptions,
              headers: customHeaders,
              retryAuth: false,
            });
          }
        }

        if (shouldRecoverSession) {
          if (ENABLE_DEBUG_LOGS) {
            console.log('🔒 Authentication failed:', {
              status: response.status,
              error: errorMsg,
              url: url
            });
          }

          // The auth store owns clearing credentials and navigation. Keeping
          // that decision in one place prevents duplicate redirects and
          // avoids clearing a valid session after a failed login attempt.
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('session-expired', {
              detail: {
                message: data.message || 'Your session has expired. Please login again.',
                endpoint
              }
            }));
          }
        }
        
        // Surface only intentional backend copy (validation/business errors on
        // 4xx). Server faults and missing messages collapse to a generic note so
        // no status text or internal detail reaches the UI.
        const isClientError = response.status >= 400 && response.status < 500;
        const businessMessage = isClientError ? (data?.error || data?.message) : null;
        const errorMessage = businessMessage || GENERIC_ERROR;

        if (ENABLE_DEBUG_LOGS) {
          console.error('❌ API Error Details:', {
            status: response.status,
            statusText: response.statusText,
            rawError: data?.error || data?.message,
            fullResponse: data
          });
        }

        const apiError = userError(errorMessage, {
          status: response.status,
          payload: data
        });
        throw apiError;
      }

      return data;
    } catch (error) {
      // Transport-level failure (DNS, offline, unreachable host, CORS). Never
      // surface the backend URL or transport details — show a generic message
      // and keep the raw cause for debugging only.
      if (isNetworkError(error)) {
        if (ENABLE_DEBUG_LOGS) {
          console.error('❌ Network Error:', {
            url: url,
            originalError: error.message,
            apiBaseUrl: API_BASE_URL
          });
        }
        throw userError(GENERIC_NETWORK_ERROR, {
          code: 'NETWORK_ERROR',
          details: error
        });
      }

      if (ENABLE_DEBUG_LOGS) {
        console.error('❌ API request failed:', {
          url: url,
          error: error.message,
          stack: error.stack
        });
      }
      throw error;
    }
  }

  // GET request
  async get(endpoint) {
    return this.request(endpoint, { method: 'GET' });
  }

  // POST request
  async post(endpoint, data) {
    const options = { method: 'POST' };
    if (data !== undefined) {
      options.body = JSON.stringify(data);
    }
    return this.request(endpoint, options);
  }

  // POST multipart/form-data request
  async postForm(endpoint, formData) {
    return this.request(endpoint, {
      method: 'POST',
      headers: this.getHeaders(false),
      body: formData,
    });
  }

  // Upload image to backend (stored in Vercel Blob)
  async uploadImage(file, type = 'profile_picture', options = {}) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('type', type);

    if (options.companyId) {
      formData.append('company_id', String(options.companyId));
    }

    return this.postForm('/uploads/images', formData);
  }

  // PUT request
  async put(endpoint, data) {
    return this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // DELETE request (optional JSON body, e.g. password confirmation)
  async delete(endpoint, data) {
    return this.request(endpoint, {
      method: 'DELETE',
      ...(data !== undefined ? { body: JSON.stringify(data) } : {}),
    });
  }

  // Authentication endpoints
  async login(email, password) {
    const response = await this.post('/auth/login', { email, password });
    if (response.token) {
      this.setToken(response.token);
    }
    return response;
  }

  async register(userData) {
    const response = await this.post('/auth/register', userData);
    if (response.token) {
      this.setToken(response.token);
    }
    return response;
  }

  async logout() {
    try {
      await this.post('/auth/logout');
    } catch (error) {
      console.error('Logout error:', error);
    } finally {
      this.setToken(null);
    }
  }

  async getProfile() {
    return this.get('/auth/profile');
  }

  async updateProfile(profileData) {
    return this.put('/auth/profile', profileData);
  }

  // Job endpoints
  async getJobs(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/jobs${queryString ? `?${queryString}` : ''}`);
  }

  async getJob(id) {
    return this.get(`/jobs/${id}`);
  }

  async createJob(jobData) {
    return this.post('/jobs', jobData);
  }

  async updateJob(id, jobData) {
    return this.put(`/jobs/${id}`, jobData);
  }

  async deleteJob(id) {
    return this.delete(`/jobs/${id}`);
  }

  async getJobCategories() {
    return this.get('/job-categories');
  }

  async bookmarkJob(jobId) {
    return this.post(`/jobs/${jobId}/bookmark`);
  }

  async removeBookmark(jobId) {
    return this.delete(`/jobs/${jobId}/bookmark`);
  }

  async getMyBookmarks() {
    return this.get('/my-bookmarks');
  }

  // Application endpoints
  async applyForJob(jobId, applicationData) {
    return this.post(`/jobs/${jobId}/apply`, applicationData);
  }

  async getApplication(id) {
    return this.get(`/applications/${id}`);
  }

  async updateApplicationStatus(id, statusData) {
    return this.put(`/applications/${id}/status`, statusData);
  }

  async getMyApplications(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/my-applications${queryString ? `?${queryString}` : ''}`);
  }

  async getJobApplications(jobId, params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/jobs/${jobId}/applications${queryString ? `?${queryString}` : ''}`);
  }

  async withdrawApplication(id) {
    return this.post(`/applications/${id}/withdraw`);
  }

  async scheduleInterview(id, interviewData) {
    return this.post(`/applications/${id}/interview`, interviewData);
  }

  // Check if user has applied for a job
  async checkApplicationStatus(jobId) {
    try {
      const applications = await this.getMyApplications();
      const jobApplication = applications.applications?.find(app => app.job_id === jobId);
      return jobApplication || null;
    } catch (error) {
      console.warn('Could not check application status:', error);
      return null;
    }
  }

  // Company endpoints
  async getCompanies(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/companies${queryString ? `?${queryString}` : ''}`);
  }

  async getCompany(id) {
    return this.get(`/companies/${id}`);
  }

  async createCompany(companyData) {
    return this.post('/companies', companyData);
  }

  async updateCompany(id, companyData) {
    return this.put(`/companies/${id}`, companyData);
  }

  async getMyCompany() {
    return this.get('/my-company');
  }

  // Featured ads endpoints
  async getFeaturedAdPackages() {
    return this.get('/featured-ad-packages');
  }

  async createFeaturedAd(adData) {
    return this.post('/featured-ads', adData);
  }

  async getMyFeaturedAds(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/featured-ads${queryString ? `?${queryString}` : ''}`);
  }

  async getFeaturedAdAnalytics(id) {
    return this.get(`/featured-ads/${id}/analytics`);
  }

  // Public endpoints (no authentication required) - connects to real ad system
  async getPublicFeaturedAds(limit = 10) {
    return this.get(`/ads/public/featured-ads?limit=${limit}`);
  }

  async getPublicFeaturedJobs(limit = 10) {
    return this.get(`/ads/public/ads?limit=${limit}`);
  }

  async getMessages(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/messages${queryString ? `?${queryString}` : ''}`);
  }

  async sendMessage(messageData) {
    return this.post('/messages', messageData);
  }

  async getConversations() {
    return this.get('/conversations');
  }

  // Recommendation endpoints
  async getJobRecommendations(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/recommendations/jobs${queryString ? `?${queryString}` : ''}`);
  }

  async getCandidateRecommendations(jobId, params = {}) {
    const queryString = new URLSearchParams({ job_id: jobId, ...params }).toString();
    return this.get(`/recommendations/candidates?${queryString}`);
  }

  async getSimilarJobs(jobId, params = {}) {
    const queryString = new URLSearchParams({ job_id: jobId, ...params }).toString();
    return this.get(`/recommendations/similar-jobs?${queryString}`);
  }

  // Admin endpoints
  async getAdminDashboard(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/dashboard${queryString ? `?${queryString}` : ''}`);
  }

  async getUsers(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/users${queryString ? `?${queryString}` : ''}`);
  }

  async toggleUserStatus(userId) {
    return this.post(`/admin/users/${userId}/toggle-status`);
  }

  async getJobsAdmin(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/jobs${queryString ? `?${queryString}` : ''}`);
  }

  async moderateJob(jobId, action) {
    return this.post(`/admin/jobs/${jobId}/moderate`, { action });
  }

  async getCompaniesAdmin(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/companies${queryString ? `?${queryString}` : ''}`);
  }

  async verifyCompany(companyId) {
    return this.post(`/admin/companies/${companyId}/verify`);
  }

  async getRevenueAnalytics(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/analytics/revenue${queryString ? `?${queryString}` : ''}`);
  }

  async getUserAnalytics(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/admin/analytics/users${queryString ? `?${queryString}` : ''}`);
  }

  async getSystemHealth() {
    return this.get('/admin/system-health');
  }

  // Statistics endpoints
  async getApplicationStats() {
    return this.get('/application-stats');
  }

  async getProfileViews(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/user/profile-views${queryString ? `?${queryString}` : ''}`);
  }

  async getInterviewSchedule(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/interviews${queryString ? `?${queryString}` : ''}`);
  }

  async getMyInterviews(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/my-interviews${queryString ? `?${queryString}` : ''}`);
  }

  async getSkillGaps(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/skill-analysis/gaps${queryString ? `?${queryString}` : ''}`);
  }

  async getCareerInsights(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/career-insights${queryString ? `?${queryString}` : ''}`);
  }

  // Check if job is bookmarked
  async checkJobBookmark(jobId) {
    try {
      const bookmarks = await this.getMyBookmarks();
      const bookmarkList = bookmarks.bookmarks || [];
      return bookmarkList.some(b => b.job_id === jobId || b.job?.id === jobId);
    } catch (error) {
      console.warn('Could not check bookmark status:', error);
      return false;
    }
  }

  // Employer Dashboard specific endpoints
  async getMyJobs(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/jobs${queryString ? `?${queryString}` : ''}`);
  }

  async getRecentApplications(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/my-applications${queryString ? `?${queryString}` : ''}`);
  }

  // Enhanced endpoints for employer dashboard
  async getJobPerformanceStats() {
    return this.get('/jobs/performance-stats');
  }

  async getCandidateRecommendationsForEmployer(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/employer/top-candidates${queryString ? `?${queryString}` : ''}`);
  }

  // New employer-specific endpoints
  async getEmployerDashboardStats() {
    const response = await this.get('/employer/dashboard/stats');
    return response?.stats || response;
  }

  async getEmployerApplications(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/employer/applications${queryString ? `?${queryString}` : ''}`);
  }

  async bulkApplicationAction(actionData) {
    return this.post('/employer/applications/bulk-action', actionData);
  }

  async getTopCandidates(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/employer/top-candidates${queryString ? `?${queryString}` : ''}`);
  }

  async searchCandidates(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/employer/candidate-search${queryString ? `?${queryString}` : ''}`);
  }

  async getEmployerVerificationStatus() {
    return this.get('/auth/employer/verification-status');
  }

  async getEmployerOnboardingStatus() {
    return this.get('/auth/employer/onboarding-status');
  }

  async bulkJobAction(actionData) {
    return this.post('/jobs/bulk-action', actionData);
  }

  // Additional job management methods
  async getMyJobsWithStats(params = {}) {
    const queryString = new URLSearchParams(params).toString();
    return this.get(`/my-jobs${queryString ? `?${queryString}` : ''}`);
  }

  async toggleJobStatus(jobId, status) {
    return this.put(`/jobs/${jobId}`, { status });
  }

  async promoteJobToFeatured(jobId, packageData) {
    return this.post(`/jobs/${jobId}/promote`, packageData);
  }

  async duplicateJob(jobId) {
    return this.post(`/jobs/${jobId}/duplicate`);
  }

  async getJobAnalytics(jobId) {
    return this.get(`/jobs/${jobId}/analytics`);
  }

  async archiveJob(jobId) {
    return this.put(`/jobs/${jobId}`, { status: 'archived' });
  }

  // ===== JOB SEEKER PROFILE ENDPOINTS =====

  // Get job seeker profile (uses the main profile endpoint)
  async getJobSeekerProfile() {
    return this.get('/auth/profile');
  }

  // Update job seeker profile (uses the main profile endpoint)
  async updateJobSeekerProfile(profileData) {
    return this.put('/auth/profile', profileData);
  }

  // Change password
  async changePassword(passwordData) {
    return this.put('/auth/change-password', passwordData);
  }

  // Get notification preferences
  async getNotificationPreferences() {
    return this.get('/enhanced-notifications/notification-preferences');
  }

  // Update notification preferences
  async updateNotificationPreferences(preferences) {
    return this.put('/enhanced-notifications/notification-preferences', preferences);
  }

  // Get privacy settings
  async getPrivacySettings() {
    return this.get('/user/privacy-settings');
  }

  // Update privacy settings
  async updatePrivacySettings(settings) {
    return this.put('/user/privacy-settings', settings);
  }

  // Export profile data
  async exportProfileData() {
    return this.get('/user/export-data');
  }

  // Delete account
  async deleteAccount(data) {
    return this.delete('/auth/delete-account', data);
  }

  // Get profile completion
  async getProfileCompletion() {
    return this.get('/user/profile-completion');
  }

  // Get activity summary
  async getActivitySummary() {
    return this.get('/user/activity-summary');
  }

  // Send verification email
  async sendVerificationEmail() {
    return this.post('/auth/send-verification-email');
  }

  // Verify email
  async verifyEmail(token) {
    return this.post('/auth/verify-email', { token });
  }

  // ===== COMPANY PROFILE ENDPOINTS =====

  // Get company profile
  async getMyCompanyProfile() {
    return this.get('/my-company');
  }

  // Create company profile
  async createCompanyProfile(companyData) {
    return this.post('/companies', companyData);
  }

  // Update company profile
  async updateCompanyProfile(companyId, companyData) {
    return this.put(`/companies/${companyId}`, companyData);
  }

  // Add company benefit
  async addCompanyBenefit(companyId, benefitData) {
    return this.post(`/companies/${companyId}/benefits`, benefitData);
  }

  // Delete company benefit
  async deleteCompanyBenefit(benefitId) {
    return this.delete(`/my-company/benefits/${benefitId}`);
  }

  // Add company team member
  async addCompanyTeamMember(companyId, memberData) {
    return this.post(`/companies/${companyId}/team`, memberData);
  }

  // Delete company team member
  async deleteCompanyTeamMember(memberId) {
    return this.delete(`/my-company/team/${memberId}`);
  }

  // ===== COMPANY SETTINGS ENDPOINTS =====

  // Get company account settings
  async getCompanyAccountSettings() {
    return this.get('/my-company/settings/account');
  }

  // Update company account settings
  async updateCompanyAccountSettings(settings) {
    return this.put('/my-company/settings/account', settings);
  }

  // Get company security settings
  async getCompanySecuritySettings() {
    return this.get('/my-company/settings/security');
  }

  // Update company security settings
  async updateCompanySecuritySettings(settings) {
    return this.put('/my-company/settings/security', settings);
  }

  // Get company notification settings
  async getCompanyNotificationSettings() {
    return this.get('/my-company/settings/notifications');
  }

  // Update company notification settings
  async updateCompanyNotificationSettings(settings) {
    return this.put('/my-company/settings/notifications', settings);
  }

  // Get company privacy settings
  async getCompanyPrivacySettings() {
    return this.get('/my-company/settings/privacy');
  }

  // Update company privacy settings
  async updateCompanyPrivacySettings(settings) {
    return this.put('/my-company/settings/privacy', settings);
  }

  // Get company billing settings
  async getCompanyBillingSettings() {
    return this.get('/my-company/settings/billing');
  }

  // Update company billing settings
  async updateCompanyBillingSettings(settings) {
    return this.put('/my-company/settings/billing', settings);
  }

  // Export company data
  async exportCompanyData(dataType) {
    return this.get(`/my-company/export-data/${dataType}`);
  }

  // Delete company account
  async deleteCompanyAccount() {
    return this.delete('/my-company/delete');
  }

  // ===== PROFILE EXTENSIONS ENDPOINTS =====
  
  // Work Experience
  async getWorkExperiences() {
    return this.get('/profile/work-experience');
  }

  async addWorkExperience(data) {
    return this.post('/profile/work-experience', data);
  }

  async updateWorkExperience(id, data) {
    return this.put(`/profile/work-experience/${id}`, data);
  }

  async deleteWorkExperience(id) {
    return this.delete(`/profile/work-experience/${id}`);
  }

  // Education
  async getEducations() {
    return this.get('/profile/education');
  }

  async addEducation(data) {
    return this.post('/profile/education', data);
  }

  async updateEducation(id, data) {
    return this.put(`/profile/education/${id}`, data);
  }

  async deleteEducation(id) {
    return this.delete(`/profile/education/${id}`);
  }

  // Certifications
  async getCertifications() {
    return this.get('/profile/certifications');
  }

  async addCertification(data) {
    return this.post('/profile/certifications', data);
  }

  async updateCertification(id, data) {
    return this.put(`/profile/certifications/${id}`, data);
  }

  async deleteCertification(id) {
    return this.delete(`/profile/certifications/${id}`);
  }

  // Projects
  async getProjects() {
    return this.get('/profile/projects');
  }

  async addProject(data) {
    return this.post('/profile/projects', data);
  }

  async updateProject(id, data) {
    return this.put(`/profile/projects/${id}`, data);
  }

  async deleteProject(id) {
    return this.delete(`/profile/projects/${id}`);
  }

  // Awards
  async getAwards() {
    return this.get('/profile/awards');
  }

  async addAward(data) {
    return this.post('/profile/awards', data);
  }

  async updateAward(id, data) {
    return this.put(`/profile/awards/${id}`, data);
  }

  async deleteAward(id) {
    return this.delete(`/profile/awards/${id}`);
  }

  // Languages
  async getLanguages() {
    return this.get('/profile/languages');
  }

  async addLanguage(data) {
    return this.post('/profile/languages', data);
  }

  async updateLanguage(id, data) {
    return this.put(`/profile/languages/${id}`, data);
  }

  async deleteLanguage(id) {
    return this.delete(`/profile/languages/${id}`);
  }

  // Volunteer Experience
  async getVolunteerExperiences() {
    return this.get('/profile/volunteer-experience');
  }

  async addVolunteerExperience(data) {
    return this.post('/profile/volunteer-experience', data);
  }

  async updateVolunteerExperience(id, data) {
    return this.put(`/profile/volunteer-experience/${id}`, data);
  }

  async deleteVolunteerExperience(id) {
    return this.delete(`/profile/volunteer-experience/${id}`);
  }

  // Professional Memberships
  async getProfessionalMemberships() {
    return this.get('/profile/professional-memberships');
  }

  async addProfessionalMembership(data) {
    return this.post('/profile/professional-memberships', data);
  }

  async updateProfessionalMembership(id, data) {
    return this.put(`/profile/professional-memberships/${id}`, data);
  }

  async deleteProfessionalMembership(id) {
    return this.delete(`/profile/professional-memberships/${id}`);
  }

  // Complete Profile
  async getCompleteProfile() {
    return this.get('/profile/complete-profile');
  }

  async updateCompleteProfile(data) {
    return this.put('/profile/complete-profile', data);
  }

  // CV Auto-Fill (legacy)
  async cvExtractText(file) {
    const formData = new FormData();
    formData.append('cv_file', file);
    return this.postForm('/profile/cv-extract', formData);
  }

  async cvParseWithAI(extractedText) {
    return this.post('/profile/cv-parse', { extracted_text: extractedText });
  }

  async cvAutoFill(parsedProfile) {
    return this.post('/profile/cv-autofill', { parsed_profile: parsedProfile });
  }

  // Reviewed CV imports (no profile writes until you approve)
  async createCvImport(file) {
    const formData = new FormData();
    formData.append('cv_file', file);
    return this.postForm('/profile/cv/imports', formData);
  }

  async listCvImports() {
    return this.get('/profile/cv/imports');
  }

  async getCvImport(importId) {
    return this.get(`/profile/cv/imports/${importId}`);
  }

  async reviewCvImport(importId, decisions) {
    return this.post(`/profile/cv/imports/${importId}/review`, { decisions });
  }

  async applyCvImport(importId, { decisions, approveAll, confirmApproveAll } = {}) {
    const body = {};
    if (decisions) body.decisions = decisions;
    if (approveAll) body.approve_all = true;
    if (confirmApproveAll) body.confirm_approve_all = true;
    return this.post(`/profile/cv/imports/${importId}/apply`, body);
  }

  async rejectCvImport(importId) {
    return this.post(`/profile/cv/imports/${importId}/reject`);
  }

  // Profile Analysis & Export
  async getProfileCompletenessAnalysis() {
    return this.get('/profile/completeness-analysis');
  }

  async getProfileKeywordsAnalysis() {
    return this.get('/profile/keywords-analysis');
  }

  async exportProfileText() {
    return this.get('/profile/export-text');
  }

  async exportProfileJSON() {
    return this.get('/profile/export-json');
  }

  async exportProfilePDF() {
    return this.get('/profile/export-pdf');
  }

  // References
  async getReferences() {
    return this.get('/profile/references');
  }

  async addReference(data) {
    return this.post('/profile/references', data);
  }

  async updateReference(id, data) {
    return this.put(`/profile/references/${id}`, data);
  }

  async deleteReference(id) {
    return this.delete(`/profile/references/${id}`);
  }
}
// Create and export a singleton instance
const apiService = new ApiService();
export default apiService;

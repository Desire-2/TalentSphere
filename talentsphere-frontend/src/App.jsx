import React, { useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useParams, useLocation } from 'react-router-dom';
import { Toaster } from './components/ui/sonner';
import config from './config/environment.js';
import Home from './pages/CareerLanding';
import CareerLayout from './components/career/CareerLayout';
import CareerHome from './pages/career/CareerHome';
import Onboarding from './pages/career/Onboarding';
import Discover from './pages/career/Discover';
import OpportunityDetail from './pages/career/OpportunityDetail';
import AgentWorkspace from './pages/career/AgentWorkspace';
import CareerApplications from './pages/career/Applications';
import CareerApplicationDetail from './pages/career/ApplicationDetail';
import CareerSaved from './pages/career/Saved';
import CareerDocuments from './pages/career/Documents';
import CareerDocumentDetail from './pages/career/DocumentDetail';
import ResumeIntelligenceWorkspace from './pages/career/resume-intelligence/ResumeIntelligenceWorkspace';
import CvBuilderPage from './pages/career/resume-intelligence/CvBuilderPage';
import MatchReportPage from './pages/career/resume-intelligence/MatchReportPage';
import OptimizationStudioPage from './pages/career/resume-intelligence/OptimizationStudioPage';
import CoverLetterPage from './pages/career/resume-intelligence/CoverLetterPage';
import CareerProfile from './pages/career/CareerProfile';
import CareerDevelopment from './pages/career/Development';
import CareerNotifications from './pages/career/Notifications';
import CareerSettings from './pages/career/Settings';
import MatchingCriteria from './pages/career/MatchingCriteria';
import Dashboard from './pages/Dashboard';
// Career Studio screens (parallel branch). Kept as direct imports to match the
// rest of this router; they are small and share the career shell.
import CareerStudio from './pages/jobseeker/CareerStudio';
import CareerStudioDashboard from './components/career-studio/Dashboard';
import CareerStudioCreate from './components/career-studio/CreateFlow';
import CareerStudioDocuments from './components/career-studio/DocumentsLibrary';
import CareerStudioTemplates from './components/career-studio/TemplatesGallery';
import CareerStudioPlan from './components/career-studio/PlanUsage';
import CareerStudioDocument from './components/career-studio/DocumentEditor';
import Login from './pages/auth/Login';
import Register from './pages/auth/Register';
import ForgotPassword from './pages/auth/ForgotPassword';
import ResetPassword from './pages/auth/ResetPassword';
import VerifyEmail from './pages/auth/VerifyEmail';
import Profile from './pages/Profile';
import CompanyProfile from './pages/CompanyProfile';
import CompanyDetail from './pages/CompanyDetail';
import Companies from './pages/Companies';

// Admin Pages
import AdminDashboard from './pages/admin/AdminDashboard';
import UserManagement from './pages/admin/UserManagement';
import JobManagement from './pages/admin/JobManagement';
import EnhancedJobManagement from './pages/admin/EnhancedJobManagement';
import CompanyManagement from './pages/admin/CompanyManagement';
import AdminScholarshipManagement from './pages/admin/AdminScholarshipManagement';
import AdminCleanupManagement from './pages/admin/AdminCleanupManagement';
import NotificationManagement from './pages/admin/NotificationManagement';
import RevenueAnalytics from './pages/admin/RevenueAnalytics';
import UserAnalytics from './pages/admin/UserAnalytics';
import SystemHealth from './pages/admin/SystemHealth';
import AdminProfile from './pages/admin/AdminProfile';
import AdminSettings from './pages/admin/AdminSettings';
import AdminAdsManagement from './pages/admin/AdminAdsManagement';
import AdminReports from './pages/admin/AdminReports';
import AdminOpportunityReview from './pages/admin/AdminOpportunityReview';
import AdminCategories from './pages/admin/AdminCategories';

// External Admin Pages
import ExternalAdminDashboard from './pages/external-admin/ExternalAdminDashboard';
import ExternalJobsManagement from './pages/external-admin/ExternalJobsManagement';
import CreateExternalJob from './pages/external-admin/CreateExternalJob';
import EditExternalJob from './pages/external-admin/EditExternalJob';
import ExternalJobAnalytics from './pages/external-admin/ExternalJobAnalytics';
import ExternalJobTemplates from './pages/external-admin/ExternalJobTemplates';
import ExternalAdminProfile from './pages/external-admin/ExternalAdminProfile';
import ScholarshipsManagement from './pages/external-admin/ScholarshipsManagement';
import CreateScholarship from './pages/external-admin/CreateScholarship';
import EditScholarship from './pages/external-admin/EditScholarship';

// Public scholarship pages were replaced by Discover; legacy URLs redirect below.

// Job pages
import PostJob from './pages/jobs/PostJob';
import AIOpportunityComposer from './pages/employer/AIOpportunityComposer';

// Application Pages

// Job Seeker Pages (legacy profile/dashboard/applications/CV routes redirect
// to the unified career workspace; account settings still live here)
import ProfileSettings from './pages/jobseeker/ProfileSettings';

// Company Pages
import CompanyProfileManagement from './pages/company/CompanyProfileManagement';
import CompanySettings from './pages/company/CompanySettings';

// Ads/Advertising Pages
import AdsDashboard from './pages/ads/AdsDashboard';
import CreateCampaignWizard from './pages/ads/CreateCampaignWizard';
import CampaignDetail from './pages/ads/CampaignDetail';
import CreditsBilling from './pages/ads/CreditsBilling';

// Auth Components
import ProtectedRoute from './components/auth/ProtectedRoute';
import AdminRoute from './components/auth/AdminRoute';
import ExternalAdminRoute from './components/auth/ExternalAdminRoute';
import AnyAdminRoute from './components/auth/AnyAdminRoute';
import AuthInitializer from './components/auth/AuthInitializer';
import EmployerOnboardingRoute from './components/auth/EmployerOnboardingRoute';
import EmployerOnboarding from './pages/employer/EmployerOnboarding';

// Analytics
import GoogleAnalytics from './components/analytics/GoogleAnalytics';
import FloatingWhatsAppButton from './components/common/FloatingWhatsAppButton';

// Old public detail/apply URLs now live in Discover.
function LegacyOpportunityRedirect({ kind }) {
  const { id } = useParams();
  return <Navigate to={`/discover/${kind}/${id}`} replace />;
}

// The community widget belongs to the public site; it must not cover the
// focused authentication experience.
const AUTH_ROUTES = new Set(['/login', '/register', '/forgot-password', '/reset-password', '/verify-email']);

function GlobalFloatingCTA() {
  const { pathname } = useLocation();
  if (AUTH_ROUTES.has(pathname)) return null;
  return <FloatingWhatsAppButton />;
}

function App() {
  // Validate environment configuration on app startup
  useEffect(() => {
    const isValidEnvironment = config.validateEnvironment();
    if (!isValidEnvironment && config.isDevelopment) {
      console.warn('⚠️ Some environment variables are missing. Check .env file.');
    }
    
    if (config.FEATURES.ENABLE_DEBUG_LOGS) {
      console.log(`🚀 ${config.APP.NAME} v${config.APP.VERSION} starting in ${config.APP.ENVIRONMENT} mode`);
    }
  }, []);

  return (
    <AuthInitializer>
      <Router>
        <GoogleAnalytics />
        <Routes>
          {/* Public landing (career shell) */}
          <Route path="/" element={<CareerLayout forcePublic />}>
            <Route index element={<Home />} />
          </Route>

          {/* Opportunity discovery (public header, candidate sidebar when signed in) */}
          <Route element={<CareerLayout />}>
            <Route path="discover" element={<Discover />} />
            <Route path="discover/:kind/:id" element={<OpportunityDetail />} />
          </Route>

          {/* Legacy public job/scholarship URLs now live in Discover */}
          <Route element={<CareerLayout />}>
            <Route path="jobs" element={<Navigate to="/discover" replace />} />
            <Route path="jobs/post" element={<Navigate to="/employer/jobs/post" replace />} />
            <Route path="jobs/create" element={<Navigate to="/employer/jobs/create" replace />} />
            <Route path="jobs/:id/apply" element={<LegacyOpportunityRedirect kind="job" />} />
            <Route path="jobs/:id" element={<LegacyOpportunityRedirect kind="job" />} />
            <Route path="scholarships" element={<Navigate to="/discover?types=scholarship" replace />} />
            <Route path="scholarships/:id/apply" element={<LegacyOpportunityRedirect kind="scholarship" />} />
            <Route path="scholarships/:id/application-success" element={<LegacyOpportunityRedirect kind="scholarship" />} />
            <Route path="scholarships/:id" element={<LegacyOpportunityRedirect kind="scholarship" />} />
            <Route path="companies" element={<Companies />} />
            <Route path="companies/:id" element={<CompanyDetail />} />
            <Route path="profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
            <Route path="applications" element={<Navigate to="/career/applications" replace />} />
            <Route path="my-applications" element={<Navigate to="/career/applications" replace />} />
            <Route path="recommendations" element={<Navigate to="/career" replace />} />
          </Route>

          {/* Auth routes (no layout). /verify-email receives the token links
              sent by the backend email service. */}
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/verify-email" element={<VerifyEmail />} />

          {/* Common Dashboard Route - automatically routes to correct dashboard based on user role */}
          <Route path="/dashboard" element={
            <ProtectedRoute>
              <CareerLayout>
                <Dashboard />
              </CareerLayout>
            </ProtectedRoute>
          } />

          {/* AI-powered career workspace */}
          <Route path="/career" element={
            <ProtectedRoute requiredRole="job_seeker">
              <CareerLayout />
            </ProtectedRoute>
          }>
            <Route index element={<CareerHome />} />
            <Route path="onboarding" element={<Onboarding />} />
            <Route path="agent" element={<AgentWorkspace />} />
            <Route path="applications" element={<CareerApplications />} />
            <Route path="applications/:kind/:id" element={<CareerApplicationDetail />} />
            <Route path="saved" element={<CareerSaved />} />
            <Route path="documents" element={<CareerDocuments />} />
            <Route path="documents/:id" element={<CareerDocumentDetail />} />
            {/* Resume Intelligence tools are reachable from the CV & documents
                library and the Career Agent; they share the same career shell. */}
            <Route path="resume-intelligence" element={<ResumeIntelligenceWorkspace />} />
            <Route path="resume-intelligence/cv/:id" element={<CvBuilderPage />} />
            <Route path="resume-intelligence/match/:id" element={<MatchReportPage />} />
            <Route path="resume-intelligence/optimize/:id" element={<OptimizationStudioPage />} />
            <Route path="resume-intelligence/cover-letter/:id" element={<CoverLetterPage />} />
            <Route path="profile" element={<CareerProfile />} />
            <Route path="development" element={<CareerDevelopment />} />
            <Route path="notifications" element={<CareerNotifications />} />
            <Route path="settings" element={<CareerSettings />} />
            <Route path="matching" element={<MatchingCriteria />} />

            {/* Career Studio (CV and cover-letter workspace). It arrived on a
                parallel branch and keeps its own nested layout, so it hangs
                under the career shell beside the agent workspace above. */}
            <Route path="career-agent" element={<CareerStudio />}>
              <Route index element={<CareerStudioDashboard />} />
              <Route path="new" element={<CareerStudioCreate />} />
              <Route path="documents" element={<CareerStudioDocuments />} />
              <Route path="templates" element={<CareerStudioTemplates />} />
              <Route path="plan" element={<CareerStudioPlan />} />
              <Route path="document/:documentId" element={<CareerStudioDocument />} />
            </Route>
          </Route>

          {/* Employer Routes with CareerLayout (new Atlas layout) */}
          <Route path="/employer" element={
            <ProtectedRoute requiredRole="employer">
              <EmployerOnboardingRoute>
                <CareerLayout />
              </EmployerOnboardingRoute>
            </ProtectedRoute>
          }>
            <Route path="onboarding" element={<EmployerOnboarding />} />
            <Route path="dashboard" element={<Dashboard />} />
            <Route path="company-profile" element={<CompanyProfile />} />
            <Route path="company/profile" element={<CompanyProfileManagement />} />
            <Route path="company/settings" element={<CompanySettings />} />
            <Route path="jobs/post" element={<PostJob />} />
            <Route path="jobs/create" element={<PostJob />} />
            <Route path="opportunities/ai" element={<AIOpportunityComposer />} />
            <Route path="opportunities/edit/:id" element={<AIOpportunityComposer />} />
            <Route path="featured-ads" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">Featured Ads</h1>
                <p className="text-muted-foreground">Coming soon in the next phase!</p>
              </div>
            } />
            <Route path="payment" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">Payment</h1>
                <p className="text-muted-foreground">Payment integration coming soon!</p>
              </div>
            } />
            {/* Advertising Routes */}
            <Route path="ads" element={<AdsDashboard />} />
            <Route path="ads/new" element={<CreateCampaignWizard />} />
            <Route path="ads/:campaignId" element={<CampaignDetail />} />
            <Route path="ads/billing/credits" element={<CreditsBilling />} />
            <Route path="*" element={<Navigate to="/employer/dashboard" replace />} />
          </Route>

          {/* Job Seeker Routes with CareerLayout (new Atlas layout) */}
          <Route path="/jobseeker" element={
            <ProtectedRoute requiredRole="job_seeker">
              <CareerLayout />
            </ProtectedRoute>
          }>
            <Route index element={<Navigate to="/career" replace />} />
            <Route path="dashboard" element={<Navigate to="/career" replace />} />
            <Route path="profile" element={<Navigate to="/career/profile" replace />} />
            <Route path="applications" element={<Navigate to="/career/applications" replace />} />
            <Route path="cv-builder" element={<Navigate to="/career/documents" replace />} />
            {/* Account settings retains privacy, avatar and account deletion. */}
            <Route path="settings" element={<ProfileSettings />} />
            <Route path="*" element={<Navigate to="/career" replace />} />
          </Route>

          {/* Admin routes with CareerLayout (new Atlas layout) */}
          <Route path="/admin" element={
            <AdminRoute>
              <CareerLayout />
            </AdminRoute>
          }>
            <Route index element={<AdminDashboard />} />
            <Route path="users" element={<UserManagement />} />
            <Route path="opportunities" element={<AdminOpportunityReview />} />
            <Route path="opportunities/edit" element={<AIOpportunityComposer />} />
            <Route path="categories" element={<AdminCategories />} />
            <Route path="jobs" element={<JobManagement />} />
            <Route path="jobs-enhanced" element={<EnhancedJobManagement />} />
            <Route path="scholarships" element={<AdminScholarshipManagement />} />
            <Route path="scholarships/create" element={<CreateScholarship />} />
            <Route path="scholarships/:id/edit" element={<EditScholarship />} />
            <Route path="companies" element={<CompanyManagement />} />
            <Route path="cleanup" element={<AdminCleanupManagement />} />
            <Route path="notifications" element={<NotificationManagement />} />
            <Route path="ads" element={<AdminAdsManagement />} />
            <Route path="reports" element={<AdminReports />} />
            <Route path="analytics" element={<RevenueAnalytics />} />
            <Route path="user-analytics" element={<UserAnalytics />} />
            <Route path="system-health" element={<SystemHealth />} />
            <Route path="profile" element={<AdminProfile />} />
            <Route path="settings" element={<AdminSettings />} />
          </Route>

          {/* External Admin routes with CareerLayout (new Atlas layout) */}
          <Route path="/external-admin" element={
            <ExternalAdminRoute>
              <CareerLayout />
            </ExternalAdminRoute>
          }>
            <Route index element={<ExternalAdminDashboard />} />
            <Route path="jobs" element={<ExternalJobsManagement />} />
            <Route path="jobs/create" element={<CreateExternalJob />} />
            <Route path="jobs/:id/edit" element={<EditExternalJob />} />
            <Route path="scholarships" element={<ScholarshipsManagement />} />
            <Route path="scholarships/create" element={<CreateScholarship />} />
            <Route path="scholarships/:id/edit" element={<EditScholarship />} />
            <Route path="analytics" element={<ExternalJobAnalytics />} />
            <Route path="templates" element={<ExternalJobTemplates />} />
            <Route path="profile" element={<ExternalAdminProfile />} />
            <Route path="jobs/import" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">Import Jobs</h1>
                <p className="text-muted-foreground">Bulk import feature coming soon!</p>
              </div>
            } />
            <Route path="applications" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">Applications</h1>
                <p className="text-muted-foreground">Application management coming soon!</p>
              </div>
            } />
            <Route path="sources" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">External Sources</h1>
                <p className="text-muted-foreground">Source management coming soon!</p>
              </div>
            } />
            <Route path="settings" element={
              <div className="container mx-auto px-4 py-20 text-center">
                <h1 className="text-4xl font-bold mb-4">Settings</h1>
                <p className="text-muted-foreground">Settings page coming soon!</p>
              </div>
            } />
          </Route>

          {/* 404 - redirect all unknown routes to home */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <GlobalFloatingCTA />
      </Router>
      <Toaster />
    </AuthInitializer>
  );
}

export default App;
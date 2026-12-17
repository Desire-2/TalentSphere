import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bell,
  Bookmark,
  Briefcase,
  BriefcaseBusiness,
  Building2,
  BarChart3,
  FileText,
  GraduationCap,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  MessageSquareText,
  Megaphone,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Tags,
  Trash2,
  TrendingUp,
  Users,
  UserRound,
  X,
} from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import { useSessionManager } from '../../hooks/useSessionManager';
import { BrandLogo } from './ui';

/* ------------------------------------------------------------------ */
/* Job Seeker navigation                                              */
/* ------------------------------------------------------------------ */

const JOBSEEKER_NAVIGATION = [
  { section: 'Workspace' },
  { to: '/career', label: 'Home', icon: LayoutDashboard, end: true },
  { to: '/discover', label: 'Discover', icon: Search },
  { to: '/career/agent', label: 'AI career agent', icon: MessageSquareText, accent: true },
  { section: 'My progress' },
  { to: '/career/applications', label: 'Applications', icon: BriefcaseBusiness },
  { to: '/career/saved', label: 'Saved', icon: Bookmark },
  { to: '/career/documents', label: 'CV & documents', icon: FileText },
  { section: 'My career' },
  { to: '/career/profile', label: 'Career profile', icon: UserRound },
  { to: '/career/development', label: 'Career development', icon: GraduationCap },
  { to: '/career/notifications', label: 'Notifications', icon: Bell },
  { to: '/career/settings', label: 'Settings', icon: Settings },
];

/* ------------------------------------------------------------------ */
/* Employer navigation                                                */
/* ------------------------------------------------------------------ */

const EMPLOYER_NAVIGATION = [
  { section: 'Workspace' },
  { to: '/employer/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/employer/dashboard?tab=jobs', label: 'Opportunities', icon: BriefcaseBusiness },
  { to: '/employer/opportunities/ai', label: 'Create with AI', icon: Sparkles, accent: true },
  { to: '/employer/jobs/post', label: 'Classic job form', icon: Briefcase },
  { to: '/employer/dashboard?tab=applications', label: 'Applications', icon: FileText },
  { to: '/employer/dashboard?tab=candidates', label: 'Candidates', icon: Users },
  { to: '/employer/dashboard?tab=analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/employer/ads', label: 'Ads', icon: Megaphone },
  { section: 'Organization' },
  { to: '/employer/company/profile', label: 'Company profile', icon: Building2 },
  { to: '/employer/company/settings', label: 'Settings', icon: Settings },
];

/* ------------------------------------------------------------------ */
/* Admin navigation                                                   */
/* ------------------------------------------------------------------ */

const ADMIN_NAVIGATION = [
  { section: 'Administration' },
  { to: '/admin', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/admin/opportunities', label: 'Opportunities', icon: BriefcaseBusiness, accent: true },
  { to: '/admin/categories', label: 'Categories', icon: Tags },
  { to: '/admin/reports', label: 'Reports', icon: FileText },
  { section: 'Directory' },
  { to: '/admin/users', label: 'Users', icon: Users },
  { to: '/admin/companies', label: 'Companies', icon: Building2 },
  { to: '/discover', label: 'Public directory', icon: Search },
  { section: 'Platform' },
  { to: '/admin/ads', label: 'Ads Management', icon: Megaphone },
  { to: '/admin/notifications', label: 'Notifications', icon: Mail },
  { to: '/admin/analytics', label: 'Revenue Analytics', icon: BarChart3 },
  { to: '/admin/user-analytics', label: 'User Analytics', icon: TrendingUp },
  { to: '/admin/system-health', label: 'System Health', icon: Activity },
  { to: '/admin/cleanup', label: 'Cleanup', icon: Trash2 },
  { to: '/admin/settings', label: 'Settings', icon: Settings },
];

const EXTERNAL_ADMIN_NAVIGATION = [
  { section: 'Workspace' },
  { to: '/external-admin', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/discover', label: 'Public directory', icon: Search },
  { section: 'My opportunities' },
  { to: '/external-admin/jobs', label: 'Jobs', icon: BriefcaseBusiness },
  { to: '/external-admin/scholarships', label: 'Scholarships', icon: GraduationCap },
  { to: '/external-admin/jobs/create', label: 'Create opportunity', icon: Sparkles, accent: true },
  { section: 'Insights' },
  { to: '/external-admin/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/external-admin/templates', label: 'Templates', icon: FileText },
  { section: 'Account' },
  { to: '/external-admin/profile', label: 'Profile', icon: UserRound },
  { to: '/external-admin/settings', label: 'Settings', icon: Settings },
];

const sectionStyles = 'px-3 pb-1 pt-5 text-[10px] font-semibold uppercase tracking-[0.18em] text-[#6E84A3]';
const navItemStyles = ({ isActive }) =>
  `career-nav-item ${isActive ? 'active' : ''}`;

function renderNavItem(item, onNavigate) {
  if (item.section) {
    return (
      <p key={item.section} className={sectionStyles}>
        {item.section}
      </p>
    );
  }
  const Icon = item.icon;
  return (
    <NavLink
      key={item.to}
      to={item.to}
      end={item.end}
      onClick={onNavigate}
      className={navItemStyles}
    >
      <Icon size={17} strokeWidth={1.8} />
      <span>{item.label}</span>
      {item.accent && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-[#3ECFB2]" />}
    </NavLink>
  );
}

function SidebarContent({ onNavigate, user, logout, navigation }) {
  const navigate = useNavigate();
  const roleLabel =
    user?.role === 'employer'
      ? 'Employer workspace'
      : user?.role === 'admin'
        ? 'Administration'
        : 'Career workspace';
  const sectionTitle =
    user?.role === 'job_seeker' ? 'Career workspace' : roleLabel;

  return (
    <div className="flex h-full flex-col">
      <div className="px-5 pb-6 pt-6">
        <BrandLogo dark />
        <p className="mt-2 pl-1 text-[11px] uppercase tracking-[0.16em] text-[#7E93B0]">
          {sectionTitle}
        </p>
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 pb-4" aria-label="Navigation">
        {navigation.map((item) => renderNavItem(item, onNavigate))}
      </nav>
      <div className="border-t border-white/10 p-4">
        <Link
          to={user?.role === 'job_seeker' ? '/career' : '/'}
          className="career-nav-item mb-2 !text-[#AFC0D6]"
          onClick={onNavigate}
        >
          <BriefcaseBusiness size={17} />
          <span>
            {user?.role === 'job_seeker' ? 'Back to workspace' : 'Home'}
          </span>
        </Link>
        <div className="flex items-center gap-3 rounded-xl bg-white/5 p-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#3ECFB2] text-sm font-bold text-[#0B1C3A]">
            {(user?.first_name?.[0] || 'A')}{(user?.last_name?.[0] || '')}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-white">{user?.first_name} {user?.last_name}</p>
            <p className="truncate text-xs text-[#8FA3BE]">{user?.email}</p>
          </div>
          <button
            type="button"
            aria-label="Log out"
            className="text-[#8FA3BE] transition hover:text-white"
            onClick={async () => { await logout(); navigate('/'); }}
          >
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </div>
  );
}

const PAGE_TITLES = [
  ['/career/agent', 'AI career agent'],
  ['/career/applications', 'Applications'],
  ['/career/documents', 'CV & documents'],
  ['/career/development', 'Career development'],
  ['/career/notifications', 'Notifications'],
  ['/career/settings', 'Settings'],
  ['/career/profile', 'Career profile'],
  ['/career/saved', 'Saved opportunities'],
  ['/discover', 'Discover opportunities'],
  ['/career/onboarding', 'Set up your career profile'],
  ['/career', 'Your career home'],
  ['/employer/dashboard', 'Employer dashboard'],
  ['/employer/opportunities/ai', 'Create with AI'],
  ['/employer/opportunities/edit', 'Edit opportunity'],
  ['/employer/company/profile', 'Company profile'],
  ['/employer/company/settings', 'Company settings'],
  ['/external-admin', 'External admin dashboard'],
  ['/external-admin/jobs', 'My jobs'],
  ['/external-admin/scholarships', 'My scholarships'],
  ['/admin', 'Admin dashboard'],
  ['/admin/opportunities/edit', 'Edit opportunity'],
  ['/admin/opportunities', 'Opportunities'],
  ['/admin/categories', 'Categories'],
  ['/admin/users', 'Users'],
  ['/admin/jobs-enhanced', 'Job management'],
  ['/admin/scholarships', 'Scholarship management'],
  ['/admin/companies', 'Companies'],
  ['/admin/ads', 'Ads Management'],
  ['/admin/analytics', 'Revenue Analytics'],
  ['/admin/settings', 'Settings'],
];

export default function CareerLayout({ forcePublic = false }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout, isAuthenticated } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  // Session validation for privileged roles (hook handles unauthenticated case internally)
  useSessionManager({
    validateInterval: 5 * 60 * 1000,
    onSessionExpired: async () => {
      await logout();
      navigate('/');
    },
  });

  const title =
    PAGE_TITLES.find(
      ([path]) =>
        location.pathname === path ||
        (path !== '/career' && location.pathname.startsWith(path)),
    )?.[1] || 'Career workspace';

  const role = user?.role;
  const isJobSeeker = role === 'job_seeker';
  const isEmployer = role === 'employer';
  const isExternalAdmin = role === 'external_admin';

  const navigation = isJobSeeker
    ? JOBSEEKER_NAVIGATION
    : isEmployer
      ? EMPLOYER_NAVIGATION
      : isExternalAdmin
        ? EXTERNAL_ADMIN_NAVIGATION
        : ADMIN_NAVIGATION;

  if (forcePublic || !isAuthenticated) {
    const workspaceLink =
      role === 'job_seeker'
        ? '/career'
        : role === 'employer'
          ? '/employer/dashboard'
          : '/admin';
    return (
      <div className="career-root">
        <header className="sticky top-0 z-30 border-b border-[#E3E1DC] bg-[#F7F5F2]">
          <div className="career-shell flex h-16 items-center justify-between gap-4">
            <BrandLogo />
            <nav className="flex items-center gap-2" aria-label="Public navigation">
              <Link to="/" className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex">
                Home
              </Link>
              <Link to="/discover" className="career-btn career-btn-ghost career-btn-sm">
                Discover
              </Link>
              {isAuthenticated ? (
                <Link to={workspaceLink} className="career-btn career-btn-primary career-btn-sm">
                  {role === 'job_seeker' ? 'Open workspace' : 'My workspace'}
                </Link>
              ) : (
                <>
                  <Link to="/login" className="career-btn career-btn-outline career-btn-sm">
                    Sign in
                  </Link>
                  <Link to="/register" className="career-btn career-btn-primary career-btn-sm">
                    Create account
                  </Link>
                </>
              )}
            </nav>
          </div>
        </header>
        <main id="career-main">
          <Outlet />
        </main>
        <footer className="border-t border-[#E3E1DC] bg-[#F7F5F2]">
          <div className="career-shell flex flex-col gap-4 py-8 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <BrandLogo />
              <p className="mt-2 text-xs text-[#5D6B7E]">
                Opportunities, preparation and honest progress for African talent.
              </p>
            </div>
            <nav className="flex flex-wrap gap-x-5 gap-y-2 text-sm" aria-label="Footer navigation">
              <Link to="/discover" className="text-[#33404F] no-underline hover:text-[#1F9C86]">
                Discover
              </Link>
              <Link to="/discover?types=scholarship" className="text-[#33404F] no-underline hover:text-[#1F9C86]">
                Scholarships
              </Link>
              <Link to="/companies" className="text-[#33404F] no-underline hover:text-[#1F9C86]">
                Companies
              </Link>
            </nav>
          </div>
        </footer>
      </div>
    );
  }

  return (
    <div className="career-root">
      <a
        href="#career-main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-[120] focus:rounded-lg focus:bg-white focus:px-4 focus:py-2"
      >
        Skip to content
      </a>
      <aside className="career-sidebar fixed inset-y-0 left-0 z-40 hidden w-[264px] lg:block">
        <SidebarContent onNavigate={() => setMobileOpen(false)} user={user} logout={logout} navigation={navigation} />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-[80] lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-[#0B1C3A]/50"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="career-sidebar absolute inset-y-0 left-0 w-[280px]">
            <button
              type="button"
              className="absolute right-3 top-4 text-white"
              onClick={() => setMobileOpen(false)}
              aria-label="Close menu"
            >
              <X size={20} />
            </button>
            <SidebarContent
              onNavigate={() => setMobileOpen(false)}
              user={user}
              logout={logout}
              navigation={navigation}
            />
          </aside>
        </div>
      )}

      <div className="lg:pl-[264px]">
        <header className="sticky top-0 z-30 border-b border-[#E3E1DC] bg-[#F7F5F2]/95 backdrop-blur">
          <div className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3">
              <button
                type="button"
                className="career-btn career-btn-ghost career-btn-sm lg:hidden"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
              >
                <Menu size={20} />
              </button>
              <h2 className="career-display text-lg text-[#0B1C3A]">{title}</h2>
            </div>
            <div className="flex items-center gap-2">
              {isEmployer ? (
                <>
                  <Link
                    to="/discover"
                    className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex"
                    aria-label="View public directory"
                  >
                    <Search size={17} />
                  </Link>
                  <Link
                    to="/employer/dashboard?tab=applications"
                    className="career-btn career-btn-ghost career-btn-sm"
                  >
                    <FileText size={16} />
                    <span className="hidden sm:inline">Applications</span>
                  </Link>
                  <Link
                    to="/employer/opportunities/ai"
                    className="career-btn career-btn-teal career-btn-sm"
                  >
                    <Sparkles size={15} />
                    <span className="hidden sm:inline">Create opportunity</span>
                    <span className="sm:hidden">Create</span>
                  </Link>
                </>
              ) : role === 'admin' ? (
                <>
                  <Link
                    to="/discover"
                    className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex"
                    aria-label="View public directory"
                  >
                    <Search size={17} />
                  </Link>
                  <Link
                    to="/admin/reports"
                    className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex"
                  >
                    <Bell size={16} />
                    <span className="hidden lg:inline">Reports</span>
                  </Link>
                  <Link
                    to="/admin/opportunities"
                    className="career-btn career-btn-teal career-btn-sm"
                  >
                    <ShieldCheck size={15} />
                    <span className="hidden sm:inline">Opportunities</span>
                    <span className="sm:hidden">Manage</span>
                  </Link>
                </>
              ) : role === 'external_admin' ? (
                <>
                  <Link
                    to="/discover"
                    className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex"
                    aria-label="View public directory"
                  >
                    <Search size={17} />
                  </Link>
                  <Link
                    to="/external-admin/jobs"
                    className="career-btn career-btn-teal career-btn-sm"
                  >
                    <Briefcase size={15} />
                    <span className="hidden sm:inline">My listings</span>
                    <span className="sm:hidden">Listings</span>
                  </Link>
                </>
              ) : (
                <>
                  <Link
                    to="/discover"
                    className="career-btn career-btn-ghost career-btn-sm hidden sm:inline-flex"
                    aria-label="Search opportunities"
                  >
                    <Search size={17} />
                  </Link>
                  <Link
                    to="/career/notifications"
                    className="career-btn career-btn-ghost career-btn-sm"
                    aria-label="Notifications"
                  >
                    <Bell size={18} />
                  </Link>
                  <Link
                    to="/career/agent"
                    className="career-btn career-btn-teal career-btn-sm"
                  >
                    <Sparkles size={15} />
                    <span className="hidden sm:inline">Ask the agent</span>
                    <span className="sm:hidden">Agent</span>
                  </Link>
                </>
              )}
            </div>
          </div>
        </header>
        <main id="career-main" className="px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

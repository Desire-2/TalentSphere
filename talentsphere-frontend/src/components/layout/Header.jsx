import { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator
} from '@/components/ui/dropdown-menu';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import {
  User,
  Settings,
  LogOut,
  Menu,
  X,
  Briefcase,
  Search,
  MessageSquare,
  Zap,
  Star,
  Shield,
  ChevronDown,
  Building2,
  Plus,
  GraduationCap,
  AlertCircle,
  RefreshCw
} from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import { getInitials } from '../../utils/helpers';

const NAV_LINK = 'atlas-nav-link';

const Header = () => {
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isScrolled, setIsScrolled] = useState(false);
  const [sessionWarning, setSessionWarning] = useState(false);
  const { user, isAuthenticated, logout, getTokenExpiration } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  const userFullName = `${user?.first_name || ''} ${user?.last_name || ''}`.trim();
  const roleLabel = user?.role?.replace('_', ' ').replace(/\b\w/g, l => l.toUpperCase());

  // Handle scroll effect for header styling
  useEffect(() => {
    const handleScroll = () => {
      setIsScrolled(window.scrollY > 10);
    };

    window.addEventListener('scroll', handleScroll);
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  // Close mobile menu whenever route changes.
  useEffect(() => {
    setIsMobileMenuOpen(false);
  }, [location.pathname]);

  // Keep menu state in sync with viewport transitions.
  useEffect(() => {
    const handleResize = () => {
      if (window.innerWidth >= 1024) {
        setIsMobileMenuOpen(false);
      }
    };

    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  // Prevent background scroll when the mobile overlay is open.
  useEffect(() => {
    document.body.style.overflow = isMobileMenuOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [isMobileMenuOpen]);

  // Monitor token expiration and show warnings
  useEffect(() => {
    if (!isAuthenticated) {
      setSessionWarning(false);
      return;
    }

    const checkTokenExpiration = () => {
      const expiration = getTokenExpiration();
      if (!expiration) return;

      const now = Date.now();
      const timeUntilExpiry = expiration - now;
      const fiveMinutes = 5 * 60 * 1000;

      // Show warning if token expires in less than 5 minutes
      if (timeUntilExpiry > 0 && timeUntilExpiry < fiveMinutes && !sessionWarning) {
        setSessionWarning(true);
        const minutesLeft = Math.ceil(timeUntilExpiry / 60000);
        
        toast.warning('Session Expiring Soon', {
          description: `Your session will expire in ${minutesLeft} minute${minutesLeft !== 1 ? 's' : ''}. Please save your work.`,
          duration: 10000,
          icon: <AlertCircle className="w-5 h-5" />,
        });
      }
    };

    // Check immediately and then every minute
    checkTokenExpiration();
    const interval = setInterval(checkTokenExpiration, 60000);

    return () => clearInterval(interval);
  }, [isAuthenticated, getTokenExpiration, sessionWarning]);

  // Listen for session expired events from API
  useEffect(() => {
    const handleSessionExpired = (event) => {
      toast.error('Session Expired', {
        description: event.detail?.message || 'Your session has expired. Please login again.',
        duration: 5000,
        icon: <AlertCircle className="w-5 h-5" />,
      });
    };

    window.addEventListener('session-expired', handleSessionExpired);
    return () => window.removeEventListener('session-expired', handleSessionExpired);
  }, []);

  const handleLogout = async () => {
    try {
      await logout();
      // Logout function will handle redirect to home page
    } catch (error) {
      console.error('Logout error:', error);
      // Ensure redirect to home even on error
      navigate('/', { replace: true });
    }
  };

  const toggleMobileMenu = () => {
    setIsMobileMenuOpen(!isMobileMenuOpen);
  };

  const isActive = (to) => {
    if (to === '/discover') return location.pathname.startsWith('/discover');
    return location.pathname === to || location.pathname.startsWith(`${to}/`);
  };

  const workspacePath =
    user?.role === 'job_seeker' ? '/career'
      : user?.role === 'employer' ? '/employer/dashboard'
        : user?.role === 'admin' ? '/admin'
          : '/external-admin';

  return (
    <header
      className={`atlas-ui sticky top-0 z-50 border-b bg-white/92 backdrop-blur-xl transition-all duration-300 ${
        isScrolled ? 'border-[#101319]/12' : 'border-[#101319]/8'
      }`}
    >
      <div className="mx-auto w-full max-w-[1280px] px-4 sm:px-6 lg:px-8">
        <div className="flex min-h-[64px] items-center justify-between gap-3">
          {/* Wordmark */}
          <Link to="/" className="atlas-wordmark flex-shrink-0">
            <img
              src="/logo-192.png"
              alt="AfriTech Bridge"
              className="h-9 w-9 rounded-[9px] object-contain"
            />
            <span className="flex flex-col leading-none">
              <span className="atlas-wordmark-text text-[16px]">AfriTech <span>Bridge</span></span>
              <span className="mt-1 text-[10px] font-medium uppercase tracking-[0.16em] text-[#5D6370]">
                Opportunities
              </span>
            </span>
          </Link>

          {/* Desktop navigation */}
          <nav className="hidden lg:flex items-center gap-0.5" aria-label="Main navigation">
            <Link
              to="/discover"
              className={NAV_LINK}
              data-active={isActive('/discover') || undefined}
            >
              <Search size={15} strokeWidth={1.9} />
              <span>Discover</span>
            </Link>
            <Link
              to="/companies"
              className={NAV_LINK}
              data-active={isActive('/companies') || undefined}
            >
              <Building2 size={15} strokeWidth={1.9} />
              <span>Companies</span>
            </Link>
            <Link to="/discover?types=scholarship" className={NAV_LINK}>
              <GraduationCap size={15} strokeWidth={1.9} />
              <span>Scholarships</span>
            </Link>

            {isAuthenticated && user?.role === 'employer' && (
              <Link to="/employer/jobs/post" className={NAV_LINK} data-active={isActive('/employer/jobs/post') || undefined}>
                <Star size={15} strokeWidth={1.9} />
                <span>Post a job</span>
              </Link>
            )}
            {isAuthenticated && user?.role === 'admin' && (
              <Link to="/admin" className={NAV_LINK}>
                <Shield size={15} strokeWidth={1.9} />
                <span>Admin</span>
              </Link>
            )}
            {isAuthenticated && user?.role === 'external_admin' && (
              <Link to="/external-admin" className={NAV_LINK}>
                <GraduationCap size={15} strokeWidth={1.9} />
                <span>Manage scholarships</span>
              </Link>
            )}
          </nav>

          {/* Right side */}
          <div className="flex items-center gap-1.5">
            {isAuthenticated ? (
              <>
                <Link
                  to="/discover"
                  className="atlas-btn atlas-btn-ghost atlas-btn-sm hidden xl:inline-flex !h-9 !w-9 !p-0"
                  aria-label="Search opportunities"
                >
                  <Search size={17} strokeWidth={1.9} />
                </Link>

                <button
                  type="button"
                  className="atlas-btn atlas-btn-ghost atlas-btn-sm hidden sm:inline-flex !h-9 !w-9 !p-0"
                  aria-label="Messages"
                  onClick={() => toast.info('Messages', { description: 'Your career conversations will appear here.' })}
                >
                  <MessageSquare size={17} strokeWidth={1.9} />
                </button>

                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <button
                      type="button"
                      className="flex items-center gap-2 rounded-full border border-[#101319]/10 bg-white py-1 pl-1 pr-2.5 text-left transition hover:border-[#101319]/20"
                    >
                      <Avatar className="h-7 w-7">
                        <AvatarImage src={user?.profile_picture} alt={user?.first_name} />
                        <AvatarFallback className="bg-[#0B1C3A] text-[11px] font-semibold text-white">
                          {getInitials(user?.first_name, user?.last_name)}
                        </AvatarFallback>
                      </Avatar>
                      <span className="hidden xl:flex flex-col leading-tight">
                        <span className="max-w-[130px] truncate text-[13px] font-semibold text-[#101319]">
                          {userFullName || 'Account'}
                        </span>
                        {roleLabel && <span className="text-[11px] text-[#5D6370]">{roleLabel}</span>}
                      </span>
                      <ChevronDown className="hidden sm:block h-3.5 w-3.5 text-[#5D6370]" />
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent
                    className="w-64 max-h-[70vh] overflow-y-auto rounded-[14px] border border-[#101319]/10 bg-white p-1.5 shadow-[0_40px_90px_-56px_rgba(16,19,25,0.55)]"
                    align="end"
                    forceMount
                  >
                    <div className="mb-1 flex items-center gap-3 rounded-[10px] bg-[#F6F6F4] p-3">
                      <Avatar className="h-9 w-9">
                        <AvatarImage src={user?.profile_picture} alt={user?.first_name} />
                        <AvatarFallback className="bg-[#0B1C3A] text-[11px] font-semibold text-white">
                          {getInitials(user?.first_name, user?.last_name)}
                        </AvatarFallback>
                      </Avatar>
                      <div className="min-w-0">
                        <p className="truncate text-[13px] font-semibold text-[#101319]">{userFullName || 'User'}</p>
                        <p className="truncate text-[11px] text-[#5D6370]">{user?.email}</p>
                        {user?.role && (
                          <Badge variant="secondary" className="mt-1 w-fit bg-[#E7F6F2] text-[10px] font-medium text-[#146B5C]">
                            {roleLabel}
                          </Badge>
                        )}
                      </div>
                    </div>

                    {/* Session Status Indicator */}
                    {(() => {
                      const expiration = getTokenExpiration();
                      if (!expiration) return null;

                      const timeUntilExpiry = expiration - Date.now();
                      const minutesLeft = Math.ceil(timeUntilExpiry / 60000);
                      const hoursLeft = Math.floor(minutesLeft / 60);

                      let statusColor = 'bg-[#E7F6F2] text-[#146B5C]';
                      let statusText = 'Session active';
                      let statusIcon = <RefreshCw className="w-3 h-3" />;

                      if (minutesLeft < 5) {
                        statusColor = 'bg-[#FDECEA] text-[#B42318]';
                        statusText = `Expires in ${minutesLeft}m`;
                        statusIcon = <AlertCircle className="w-3 h-3" />;
                      } else if (minutesLeft < 30) {
                        statusColor = 'bg-[#FDF0E4] text-[#8A4A16]';
                        statusText = `Expires in ${minutesLeft}m`;
                        statusIcon = <AlertCircle className="w-3 h-3" />;
                      } else if (hoursLeft < 2) {
                        statusText = `${minutesLeft}m remaining`;
                      } else {
                        statusText = `${hoursLeft}h remaining`;
                      }

                      return (
                        <div className={`mx-2 mb-1.5 flex items-center justify-center gap-1 rounded-full px-2 py-1 text-[11px] font-medium ${statusColor}`}>
                          {statusIcon}
                          <span>{statusText}</span>
                        </div>
                      );
                    })()}

                    <DropdownMenuSeparator className="bg-[#101319]/8" />
                    <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                      <Link to={workspacePath} className="flex items-center px-3 py-2">
                        <User className="mr-3 h-4 w-4" />
                        <span className="text-[13px] font-medium">Workspace</span>
                      </Link>
                    </DropdownMenuItem>

                    {user?.role === 'job_seeker' && (
                      <>
                        <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                          <Link to="/career/profile" className="flex items-center px-3 py-2">
                            <User className="mr-3 h-4 w-4" />
                            <span className="text-[13px] font-medium">Career profile</span>
                          </Link>
                        </DropdownMenuItem>
                        <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                          <Link to="/career/applications" className="flex items-center px-3 py-2">
                            <Briefcase className="mr-3 h-4 w-4" />
                            <span className="text-[13px] font-medium">My applications</span>
                          </Link>
                        </DropdownMenuItem>
                      </>
                    )}

                    {user?.role === 'employer' && (
                      <>
                        <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                          <Link to="/employer/company/profile" className="flex items-center px-3 py-2">
                            <Building2 className="mr-3 h-4 w-4" />
                            <span className="text-[13px] font-medium">Company profile</span>
                          </Link>
                        </DropdownMenuItem>
                        <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                          <Link to="/employer/jobs/post" className="flex items-center px-3 py-2">
                            <Plus className="mr-3 h-4 w-4" />
                            <span className="text-[13px] font-medium">Post a job</span>
                          </Link>
                        </DropdownMenuItem>
                      </>
                    )}

                    <DropdownMenuItem asChild className="cursor-pointer rounded-[10px] text-[#3C414C] focus:bg-[#F6F6F4] focus:text-[#101319]">
                      <Link to={
                        user?.role === 'job_seeker' ? '/career/settings' :
                        user?.role === 'employer' ? '/company/settings' :
                        '/profile'
                      } className="flex items-center px-3 py-2">
                        <Settings className="mr-3 h-4 w-4" />
                        <span className="text-[13px] font-medium">Settings</span>
                      </Link>
                    </DropdownMenuItem>
                    <DropdownMenuSeparator className="bg-[#101319]/8" />
                    <DropdownMenuItem onClick={handleLogout} className="cursor-pointer rounded-[10px] text-[#B42318] focus:bg-[#FDECEA] focus:text-[#B42318]">
                      <div className="flex w-full items-center px-3 py-2">
                        <LogOut className="mr-3 h-4 w-4" />
                        <span className="text-[13px] font-medium">Sign out</span>
                      </div>
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </>
            ) : (
              <>
                <Link to="/login" className="atlas-btn atlas-btn-outline atlas-btn-sm hidden sm:inline-flex">
                  Sign in
                </Link>
                <Link to="/register" className="atlas-btn atlas-btn-primary atlas-btn-sm">
                  <Zap size={14} />
                  <span>Get started</span>
                </Link>
              </>
            )}

            {/* Mobile menu button */}
            <button
              type="button"
              className="atlas-btn atlas-btn-outline atlas-btn-sm !h-9 !w-9 !p-0 lg:hidden"
              onClick={toggleMobileMenu}
              aria-label={isMobileMenuOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={isMobileMenuOpen}
            >
              {isMobileMenuOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>

        {/* Mobile navigation */}
        {isMobileMenuOpen && (
          <div className="border-t border-[#101319]/8 pb-4 pt-3 lg:hidden">
            {isAuthenticated && (
              <div className="mb-3 flex items-center gap-3 rounded-[14px] bg-[#F6F6F4] p-3">
                <Avatar className="h-9 w-9">
                  <AvatarImage src={user?.profile_picture} alt={user?.first_name} />
                  <AvatarFallback className="bg-[#0B1C3A] text-[11px] font-semibold text-white">
                    {getInitials(user?.first_name, user?.last_name)}
                  </AvatarFallback>
                </Avatar>
                <div className="min-w-0">
                  <p className="truncate text-[13px] font-semibold text-[#101319]">{userFullName || 'User'}</p>
                  <p className="truncate text-[11px] text-[#5D6370]">{user?.email}</p>
                </div>
              </div>
            )}

            <nav className="flex flex-col gap-0.5" aria-label="Mobile navigation">
              <Link to="/discover" className={NAV_LINK} data-active={isActive('/discover') || undefined}>
                <Search size={16} strokeWidth={1.9} />
                <span>Discover</span>
              </Link>
              <Link to="/companies" className={NAV_LINK} data-active={isActive('/companies') || undefined}>
                <Building2 size={16} strokeWidth={1.9} />
                <span>Companies</span>
              </Link>
              <Link to="/discover?types=scholarship" className={NAV_LINK}>
                <GraduationCap size={16} strokeWidth={1.9} />
                <span>Scholarships</span>
              </Link>
              {isAuthenticated && user?.role === 'employer' && (
                <Link to="/employer/jobs/post" className={NAV_LINK}>
                  <Star size={16} strokeWidth={1.9} />
                  <span>Post a job</span>
                </Link>
              )}
              {isAuthenticated && user?.role === 'admin' && (
                <Link to="/admin" className={NAV_LINK}>
                  <Shield size={16} strokeWidth={1.9} />
                  <span>Admin</span>
                </Link>
              )}
              {isAuthenticated && user?.role === 'external_admin' && (
                <Link to="/external-admin" className={NAV_LINK}>
                  <GraduationCap size={16} strokeWidth={1.9} />
                  <span>Manage scholarships</span>
                </Link>
              )}

              {isAuthenticated && (
                <div className="mt-2 flex flex-col gap-0.5 border-t border-[#101319]/8 pt-2">
                  <Link to={workspacePath} className={NAV_LINK}>
                    <User size={16} strokeWidth={1.9} />
                    <span>Workspace</span>
                  </Link>
                  <Link
                    to={
                      user?.role === 'job_seeker' ? '/career/settings' :
                      user?.role === 'employer' ? '/company/settings' :
                      '/profile'
                    }
                    className={NAV_LINK}
                  >
                    <Settings size={16} strokeWidth={1.9} />
                    <span>Settings</span>
                  </Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className={`${NAV_LINK} w-full !text-[#B42318]`}
                  >
                    <LogOut size={16} strokeWidth={1.9} />
                    <span>Sign out</span>
                  </button>
                </div>
              )}

              {!isAuthenticated && (
                <div className="mt-2 flex flex-col gap-2 border-t border-[#101319]/8 pt-3">
                  <Link to="/login" className="atlas-btn atlas-btn-outline atlas-btn-block">
                    Sign in
                  </Link>
                  <Link to="/register" className="atlas-btn atlas-btn-primary atlas-btn-block">
                    <Zap size={15} />
                    Get started free
                  </Link>
                </div>
              )}
            </nav>
          </div>
        )}
      </div>
    </header>
  );
};

export default Header;

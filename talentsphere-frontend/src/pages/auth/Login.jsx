import { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { Eye, EyeOff, Mail, Lock, ArrowRight, ShieldCheck, CheckCircle2 } from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import {
  getAndClearIntendedDestination,
  getPostLoginRedirect,
  extractReturnUrl
} from '../../utils/redirectUtils';

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
  password: z.string().min(1, 'Password is required')
});

const Login = () => {
  const [showPassword, setShowPassword] = useState(false);
  const { login, isLoading, error, clearError } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  // Enhanced redirect logic that checks multiple sources for intended destination
  const getRedirectDestination = (user) => {
    // First, try to get stored intended destination
    const storedDestination = getAndClearIntendedDestination();

    // Second, check location state for immediate redirect
    const stateDestination = location.state?.from;

    // Third, check URL parameters
    const urlReturnTo = extractReturnUrl(location);

    // Determine the intended destination
    let intendedDestination = null;

    if (storedDestination) {
      intendedDestination = storedDestination;
    } else if (stateDestination) {
      intendedDestination = {
        pathname: stateDestination.pathname,
        search: stateDestination.search || '',
        state: stateDestination.state || null
      };
    } else if (urlReturnTo) {
      // Parse the URL return path
      const url = new URL(urlReturnTo, window.location.origin);
      intendedDestination = {
        pathname: url.pathname,
        search: url.search,
        state: null
      };
    }

    // Get the final redirect destination
    const redirect = getPostLoginRedirect(user, intendedDestination, '/dashboard');

    return {
      pathname: redirect.pathname,
      search: redirect.search,
      ...(redirect.state && { state: redirect.state })
    };
  };

  const {
    register,
    handleSubmit,
    formState: { errors }
  } = useForm({
    resolver: zodResolver(loginSchema)
  });

  // Show redirect message if there's an intended destination
  const getRedirectMessage = () => {
    const urlReturnTo = extractReturnUrl(location);
    const stateFrom = location.state?.from?.pathname;

    if (urlReturnTo && urlReturnTo !== '/dashboard') {
      const url = new URL(urlReturnTo, window.location.origin);
      return `You'll be redirected to ${url.pathname} after signing in.`;
    } else if (stateFrom && stateFrom !== '/dashboard') {
      return `You'll be redirected to ${stateFrom} after signing in.`;
    }

    return null;
  };

  const redirectMessage = getRedirectMessage();

  const onSubmit = async (data) => {
    try {
      clearError();
      console.log('Attempting login with:', { email: data.email });
      const response = await login(data);

      // Get the redirect destination using enhanced logic
      const user = response.user;
      const redirectDestination = getRedirectDestination(user);

      console.log('Login successful, navigating to:', redirectDestination);

      // Navigate to the determined destination
      navigate(redirectDestination.pathname + (redirectDestination.search || ''), {
        replace: true,
        ...(redirectDestination.state && { state: redirectDestination.state })
      });
    } catch (error) {
      console.error('Login failed:', error);
      // Error is handled by the store
    }
  };

  return (
    <div className="atlas-ui min-h-screen bg-[#F6F6F4] lg:grid lg:grid-cols-[1.05fr_1fr]">
      {/* Editorial panel */}
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-[#0B1C3A] p-10 text-white lg:flex xl:p-14">
        <div className="absolute inset-0 opacity-[0.16] [background-image:linear-gradient(rgba(255,255,255,.35)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.35)_1px,transparent_1px)] [background-size:72px_72px]" />
        <div className="relative">
          <Link to="/" className="inline-flex items-center gap-2.5 no-underline">
            <img src="/logo-192.png" alt="AfriTech Bridge" className="h-10 w-10 rounded-[10px] bg-white object-contain p-1" />
            <span className="flex flex-col leading-none">
              <span className="font-['Inter_Tight',Inter,sans-serif] text-[17px] font-semibold tracking-[-0.03em] text-white">
                AfriTech <span className="text-[#3ECFB2]">Bridge</span>
              </span>
              <span className="mt-1 text-[10px] font-medium uppercase tracking-[0.16em] text-white/55">Opportunities</span>
            </span>
          </Link>
        </div>

        <div className="relative max-w-md">
          <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-white/15 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-[#3ECFB2]">
            Career workspace
          </p>
          <h1 className="font-['Inter_Tight',Inter,sans-serif] text-[44px] font-medium leading-[1.03] tracking-[-0.035em] text-white xl:text-[52px]">
            Your next move, grounded in evidence.
          </h1>
          <p className="mt-5 text-[15px] leading-relaxed text-white/65">
            Discover opportunities that fit your real profile, understand every match, and prepare documents you can stand behind.
          </p>
          <ul className="mt-8 space-y-3 text-[14px] text-white/80">
            {[
              'Explainable 0–100 relevance, eligibility kept separate',
              'An agent that cites your records, never invents them',
              'CVs and cover letters built only from your facts',
            ].map((item) => (
              <li key={item} className="flex items-start gap-2.5">
                <CheckCircle2 className="mt-0.5 h-4 w-4 flex-shrink-0 text-[#3ECFB2]" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex items-center gap-2 text-[12px] text-white/45">
          <ShieldCheck className="h-4 w-4" />
          <span>Session protected · Your data stays yours</span>
        </div>
      </aside>

      {/* Form */}
      <main className="flex min-h-screen items-center justify-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-[420px]">
          <div className="mb-7 flex items-center gap-2.5 lg:hidden">
            <img src="/logo-192.png" alt="AfriTech Bridge" className="h-10 w-10 rounded-[10px] object-contain" />
            <span className="flex flex-col leading-none">
              <span className="font-['Inter_Tight',Inter,sans-serif] text-[17px] font-semibold tracking-[-0.03em] text-[#101319]">
                AfriTech <span className="text-[#1F9C86]">Bridge</span>
              </span>
              <span className="mt-1 text-[10px] font-medium uppercase tracking-[0.16em] text-[#5D6370]">Opportunities</span>
            </span>
          </div>

          <div className="atlas-panel atlas-panel-pad">
            <h1 className="font-['Inter_Tight',Inter,sans-serif] text-[30px] font-medium leading-tight tracking-[-0.03em] text-[#101319]">
              Welcome back
            </h1>
            <p className="mt-2 text-[14px] text-[#5D6370]">Sign in to continue your career workspace.</p>

            {redirectMessage && (
              <div className="mt-5 rounded-[10px] bg-[#E7F6F2] px-3.5 py-2.5 text-[13px] font-medium text-[#146B5C]">
                {redirectMessage}
              </div>
            )}

            <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-5">
              {error && (
                <div role="alert" className="rounded-[10px] bg-[#FDECEA] px-3.5 py-2.5 text-[13px] font-medium text-[#B42318]">
                  {error}
                </div>
              )}

              <div>
                <label htmlFor="email" className="atlas-label">Email address</label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#9AA1AC]" />
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    placeholder="your@email.com"
                    {...register('email')}
                    aria-invalid={errors.email ? 'true' : 'false'}
                    className={`atlas-input h-11 !pl-10 ${errors.email ? '!border-[#B42318]' : ''}`}
                  />
                </div>
                {errors.email && <p className="atlas-error">{errors.email.message}</p>}
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label htmlFor="password" className="atlas-label !mb-0">Password</label>
                  <Link to="/forgot-password" className="text-[12px] font-medium text-[#1F9C86] no-underline hover:underline">
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#9AA1AC]" />
                  <input
                    id="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    {...register('password')}
                    aria-invalid={errors.password ? 'true' : 'false'}
                    className={`atlas-input h-11 !pl-10 !pr-10 ${errors.password ? '!border-[#B42318]' : ''}`}
                  />
                  <button
                    type="button"
                    className="absolute inset-y-0 right-0 flex items-center pr-3 text-[#5D6370]"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {errors.password && <p className="atlas-error">{errors.password.message}</p>}
              </div>

              <button type="submit" className="atlas-btn atlas-btn-primary atlas-btn-block atlas-btn-lg" disabled={isLoading}>
                {isLoading ? (
                  <>
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                    Signing in…
                  </>
                ) : (
                  <>
                    Sign in <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>

              <div className="flex items-center justify-center gap-3 pt-1 text-[11.5px] text-[#5D6370]">
                <span className="inline-flex items-center gap-1.5"><ShieldCheck className="h-3.5 w-3.5 text-[#1F9C86]" /> SSL secured</span>
                <span className="h-3 w-px bg-[#101319]/12" />
                <span className="inline-flex items-center gap-1.5"><Lock className="h-3.5 w-3.5 text-[#1F9C86]" /> Privacy first</span>
              </div>
            </form>

            <div className="mt-6 border-t border-[#101319]/8 pt-5 text-center text-[13px] text-[#5D6370]">
              New to AfriTech?{' '}
              <Link
                to="/register"
                state={(() => {
                  const fromState = location.state?.from;
                  const returnTo = extractReturnUrl(location);
                  const payload = {};

                  const formattedFrom = typeof fromState === 'string'
                    ? { pathname: fromState }
                    : fromState;

                  if (formattedFrom) {
                    payload.from = formattedFrom;
                  }

                  if (returnTo) {
                    payload.returnTo = returnTo;
                  }

                  return Object.keys(payload).length ? payload : undefined;
                })()}
                className="font-semibold text-[#101319] no-underline hover:underline"
              >
                Create your account
              </Link>
            </div>
          </div>

          <p className="mt-6 text-center text-[12px] text-[#5D6370]">
            By continuing you agree to our{' '}
            <Link to="/terms" className="underline underline-offset-2">Terms</Link> and{' '}
            <Link to="/privacy" className="underline underline-offset-2">Privacy Policy</Link>.
          </p>
        </div>
      </main>
    </div>
  );
};

export default Login;

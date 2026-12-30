import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { Mail, ArrowRight } from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import AuthLayout from '../../components/auth/AuthLayout';
import AuthAlert from '../../components/auth/AuthAlert';
import {
  AuthTextInput,
  AuthPasswordInput,
  AuthSubmitButton
} from '../../components/auth/AuthFields';
import {
  getAndClearIntendedDestination,
  getPostLoginRedirect,
  extractReturnUrl
} from '../../utils/redirectUtils';

const loginSchema = z.object({
  email: z.string().min(1, 'Email address is required').email('Please enter a valid email address'),
  password: z.string().min(1, 'Password is required')
});

const Login = () => {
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

  // Preserve the intended destination across the login → register round trip.
  const registerLinkState = (() => {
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
  })();

  const onSubmit = async (data) => {
    try {
      clearError();
      const response = await login(data);

      // Get the redirect destination using enhanced logic
      const user = response.user;
      const redirectDestination = getRedirectDestination(user);

      // Navigate to the determined destination
      navigate(redirectDestination.pathname + (redirectDestination.search || ''), {
        replace: true,
        ...(redirectDestination.state && { state: redirectDestination.state })
      });
    } catch (loginError) {
      // The user-safe message is surfaced by the store; keep raw details out of
      // the production console.
      if (import.meta.env.DEV) console.error('Login failed:', loginError);
    }
  };

  return (
    <AuthLayout
      eyebrow="Career workspace"
      brandTitle={(
        <>
          Your next move, grounded in <em>evidence</em>.
        </>
      )}
      brandSubtitle="Discover opportunities that fit your real profile, understand every match, and prepare documents you can stand behind."
    >
      <div className="authx-card">
        <h2 className="authx-card-title">Welcome back</h2>
        <p className="authx-card-sub">Sign in to continue your career workspace.</p>

        <div style={{ marginTop: 22 }}>
          {redirectMessage && (
            <AuthAlert variant="info">{redirectMessage}</AuthAlert>
          )}

          {error && (
            <AuthAlert variant="error">{error}</AuthAlert>
          )}

          <form onSubmit={handleSubmit(onSubmit)} noValidate>
            <AuthTextInput
              label="Email address"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              icon={Mail}
              required
              error={errors.email?.message}
              {...register('email')}
            />

            <AuthPasswordInput
              label="Password"
              autoComplete="current-password"
              placeholder="Enter your password"
              required
              error={errors.password?.message}
              afterLabel={(
                <Link to="/forgot-password" className="authx-link">
                  Forgot password?
                </Link>
              )}
              {...register('password')}
            />

            <div style={{ marginTop: 24 }}>
              <AuthSubmitButton loading={isLoading} loadingText="Signing in…">
                Sign in
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </AuthSubmitButton>
            </div>
          </form>
        </div>

        <div className="authx-divider">New to AfriTech Bridge?</div>

        <Link to="/register" state={registerLinkState} className="authx-btn authx-btn-outline authx-btn-block" style={{ textDecoration: 'none' }}>
          Create your account
        </Link>

        <p className="authx-footnote">
          By continuing you agree to our{' '}
          <a href="https://afritechbridge.online/terms" target="_blank" rel="noreferrer">Terms</a> and{' '}
          <a href="https://afritechbridge.online/privacy" target="_blank" rel="noreferrer">Privacy Policy</a>.
        </p>
      </div>
    </AuthLayout>
  );
};

export default Login;
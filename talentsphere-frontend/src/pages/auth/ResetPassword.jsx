import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { ArrowLeft, ArrowRight, ShieldCheck } from 'lucide-react';
import { authService } from '../../services/auth';
import { toUserMessage } from '../../utils/errors';
import AuthLayout from '../../components/auth/AuthLayout';
import AuthAlert from '../../components/auth/AuthAlert';
import {
  AuthPasswordInput,
  AuthSubmitButton
} from '../../components/auth/AuthFields';

const resetPasswordSchema = z.object({
  password: z.string()
    .min(8, 'Password must be at least 8 characters')
    .regex(/[A-Z]/, 'Password must contain at least one uppercase letter')
    .regex(/[a-z]/, 'Password must contain at least one lowercase letter')
    .regex(/\d/, 'Password must contain at least one number'),
  confirm_password: z.string().min(1, 'Please confirm your new password')
}).refine((data) => data.password === data.confirm_password, {
  message: "Passwords don't match",
  path: ['confirm_password']
});

const ResetPassword = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [tokenState, setTokenState] = useState('verifying'); // verifying | invalid | ready
  const [tokenError, setTokenError] = useState('');
  const [userInfo, setUserInfo] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSuccess, setIsSuccess] = useState(false);
  const [error, setError] = useState('');
  const [redirectSeconds, setRedirectSeconds] = useState(5);

  const token = searchParams.get('token');

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors }
  } = useForm({
    resolver: zodResolver(resetPasswordSchema)
  });

  const watchedPassword = watch('password');

  // Verify the reset token before showing the form.
  useEffect(() => {
    let active = true;

    const verifyToken = async () => {
      if (!token) {
        setTokenState('invalid');
        setTokenError('This reset link is missing its security token.');
        return;
      }

      try {
        const response = await authService.verifyResetToken(token);
        if (!active) return;
        if (response?.valid) {
          setUserInfo({ email: response.email, name: response.name });
          setTokenState('ready');
        } else {
          setTokenError(response?.message || 'Invalid or expired reset token');
          setTokenState('invalid');
        }
      } catch (err) {
        if (!active) return;
        setTokenError(toUserMessage(err));
        setTokenState('invalid');
      }
    };

    verifyToken();

    return () => {
      active = false;
    };
  }, [token]);

  // After a successful reset, count down to the login page.
  useEffect(() => {
    if (!isSuccess) return undefined;
    if (redirectSeconds <= 0) {
      navigate('/login', { replace: true });
      return undefined;
    }
    const timer = setTimeout(() => setRedirectSeconds((s) => s - 1), 1000);
    return () => clearTimeout(timer);
  }, [isSuccess, redirectSeconds, navigate]);

  const onSubmit = async (data) => {
    setIsSubmitting(true);
    setError('');

    try {
      await authService.resetPassword(token, data.password, data.confirm_password);
      setIsSuccess(true);
    } catch (err) {
      setError(toUserMessage(err, "We couldn't reset your password. The link may have expired — please request a new one."));
    } finally {
      setIsSubmitting(false);
    }
  };

  /* ---------------- Success ---------------- */
  if (isSuccess) {
    return (
      <AuthLayout
        eyebrow="Password reset"
        brandTitle={(
          <>
            A new key for the <em>crossing</em>.
          </>
        )}
        brandSubtitle="Your password has been updated. Sign in with your new password to continue."
      >
        <div className="authx-card" style={{ textAlign: 'center' }}>
          <div
            style={{
              width: 56,
              height: 56,
              margin: '4px auto 18px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              borderRadius: 16,
              background: 'var(--ax-teal-soft)',
              color: 'var(--ax-teal-ink)'
            }}
          >
            <ShieldCheck className="h-6 w-6" aria-hidden="true" />
          </div>

          <h2 className="authx-card-title">Password updated</h2>
          <p className="authx-card-sub">
            Your password has been reset successfully. You can now sign in with your new password.
          </p>

          <div style={{ marginTop: 24, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <Link to="/login" className="authx-btn authx-btn-primary authx-btn-block" style={{ textDecoration: 'none' }}>
              Continue to sign in
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <p className="authx-help" role="status" style={{ marginTop: 2 }}>
              Redirecting automatically in {redirectSeconds}s…
            </p>
          </div>
        </div>
      </AuthLayout>
    );
  }

  /* ---------------- Invalid / expired token ---------------- */
  if (tokenState === 'invalid') {
    return (
      <AuthLayout
        eyebrow="Password reset"
        brandTitle={(
          <>
            Even bridges need <em>fresh keys</em>.
          </>
        )}
        brandSubtitle="Reset links are single-use and expire after one hour. Request a new one and continue safely."
      >
        <div className="authx-card">
          <h2 className="authx-card-title">This link won't open</h2>
          <p className="authx-card-sub">
            {tokenError || 'Invalid or expired reset token'}
          </p>

          <div style={{ marginTop: 18 }}>
            <AuthAlert variant="info">
              This usually means the link has expired (links are valid for 1 hour), was already used,
              or was copied incompletely.
            </AuthAlert>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 8 }}>
            <Link to="/forgot-password" className="authx-btn authx-btn-primary authx-btn-block" style={{ textDecoration: 'none' }}>
              Request a new reset link
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link to="/login" className="authx-btn authx-btn-ghost authx-btn-block" style={{ textDecoration: 'none' }}>
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to sign in
            </Link>
          </div>
        </div>
      </AuthLayout>
    );
  }

  /* ---------------- Verifying ---------------- */
  if (tokenState === 'verifying') {
    return (
      <AuthLayout
        eyebrow="Password reset"
        brandTitle={(<>Checking your <em>link</em>…</>)}
        brandSubtitle="One moment while we verify your reset token."
      >
        <div className="authx-card" style={{ textAlign: 'center' }} aria-busy="true">
          <div
            style={{
              width: 44,
              height: 44,
              margin: '10px auto 18px',
              borderRadius: '50%',
              border: '3px solid rgba(16,19,25,0.12)',
              borderTopColor: 'var(--ax-teal-focus)',
              animation: 'authx-spin 0.8s linear infinite'
            }}
            aria-hidden="true"
          />
          <h2 className="authx-card-title">Verifying your reset link</h2>
          <p className="authx-card-sub">This only takes a moment.</p>
        </div>
      </AuthLayout>
    );
  }

  /* ---------------- Ready: new password form ---------------- */
  return (
    <AuthLayout
      eyebrow="Password reset"
      brandTitle={(
        <>
          Set a strong key for the <em>journey ahead</em>.
        </>
      )}
      brandSubtitle={userInfo?.name ? `Hi ${userInfo.name}, create a new password for your account.` : 'Create a new password for your account.'}
    >
      <div className="authx-card">
        <h2 className="authx-card-title">Reset your password</h2>
        <p className="authx-card-sub">
          {userInfo?.email
            ? `New password for ${userInfo.email}.`
            : "Choose a strong password you don't use elsewhere."}
        </p>

        <div style={{ marginTop: 22 }}>
          {error && <AuthAlert variant="error">{error}</AuthAlert>}

          <form onSubmit={handleSubmit(onSubmit)} noValidate>
            <AuthPasswordInput
              label="New password"
              required
              autoComplete="new-password"
              placeholder="Create a strong password"
              strengthValue={watchedPassword}
              showStrength
              showRequirements
              error={errors.password?.message}
              {...register('password')}
            />

            <AuthPasswordInput
              label="Confirm new password"
              required
              autoComplete="new-password"
              placeholder="Re-enter your new password"
              error={errors.confirm_password?.message}
              {...register('confirm_password')}
            />

            <div style={{ marginTop: 24 }}>
              <AuthSubmitButton loading={isSubmitting} loadingText="Updating password…">
                Update password
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </AuthSubmitButton>
            </div>
          </form>
        </div>

        <p className="authx-footnote">
          <Link to="/login" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to sign in
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
};

export default ResetPassword;
import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, XCircle, MailWarning, RotateCcw } from 'lucide-react';
import apiService from '../../services/api';
import { useAuthStore } from '../../stores/authStore';
import { toUserMessage } from '../../utils/errors';
import AuthLayout from '../../components/auth/AuthLayout';

const RESEND_COOLDOWN_SECONDS = 30;

const StatePanel = ({ icon, title, subtitle, children }) => (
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
        background: 'var(--ax-stone)',
        color: 'var(--ax-body)'
      }}
    >
      {icon}
    </div>
    <h2 className="authx-card-title">{title}</h2>
    <p className="authx-card-sub">{subtitle}</p>
    {children && <div style={{ marginTop: 24, display: 'flex', flexDirection: 'column', gap: 12 }}>{children}</div>}
  </div>
);

export default function VerifyEmail() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token');
  const { isAuthenticated } = useAuthStore();

  const [state, setState] = useState('verifying'); // verifying | success | error
  const [message, setMessage] = useState('');
  const [resendState, setResendState] = useState('idle'); // idle | sending | sent | error
  const [cooldown, setCooldown] = useState(0);
  const cooldownRef = useRef(null);

  useEffect(() => {
    let active = true;

    if (!token) {
      setState('error');
      setMessage('This verification link is missing its security token.');
      return () => { active = false; };
    }

    apiService.post('/auth/verify-email', { token })
      .then((response) => {
        if (!active) return;
        setState('success');
        setMessage(response?.message || 'Email verified successfully.');
      })
      .catch((error) => {
        if (!active) return;
        setState('error');
        setMessage(toUserMessage(error, 'The verification link is invalid or has expired.'));
      });

    return () => { active = false; };
  }, [token]);

  // Resend cooldown countdown.
  useEffect(() => {
    if (cooldown <= 0) return undefined;
    cooldownRef.current = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(cooldownRef.current);
  }, [cooldown]);

  const handleResend = async () => {
    setResendState('sending');
    try {
      await apiService.post('/auth/send-verification-email');
      setResendState('sent');
      setCooldown(RESEND_COOLDOWN_SECONDS);
    } catch {
      setResendState('error');
    }
  };

  if (state === 'verifying') {
    return (
      <AuthLayout
        eyebrow="Email verification"
        brandTitle={(<>Verifying <em>your email</em>…</>)}
        brandSubtitle="One moment while we confirm your address."
      >
        <StatePanel
          icon={(
            <span
              style={{
                width: 26,
                height: 26,
                display: 'block',
                borderRadius: '50%',
                border: '3px solid rgba(16,19,25,0.12)',
                borderTopColor: 'var(--ax-teal-focus)',
                animation: 'authx-spin 0.8s linear infinite'
              }}
              aria-hidden="true"
            />
          )}
          title="Verifying your email"
          subtitle="This only takes a moment."
        />
      </AuthLayout>
    );
  }

  if (state === 'success') {
    return (
      <AuthLayout
        eyebrow="Email verification"
        brandTitle={(<>You're on the <em>bridge</em>.</>)}
        brandSubtitle="Your email address is confirmed. Welcome to AfriTech Bridge."
      >
        <StatePanel
          icon={<CheckCircle2 className="h-6 w-6" style={{ color: 'var(--ax-teal-ink)' }} aria-hidden="true" />}
          title="Email verified"
          subtitle={message}
        >
          <Link to="/login" className="authx-btn authx-btn-primary authx-btn-block" style={{ textDecoration: 'none' }}>
            Continue to sign in
          </Link>
          <Link to="/" className="authx-btn authx-btn-ghost authx-btn-block" style={{ textDecoration: 'none' }}>
            Return to AfriTech Bridge
          </Link>
        </StatePanel>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      eyebrow="Email verification"
      brandTitle={(<>This link has <em>lapsed</em>.</>)}
      brandSubtitle="Verification links are single-use. You can request a fresh one below or head back to sign in."
    >
      <StatePanel
        icon={<XCircle className="h-6 w-6" style={{ color: 'var(--ax-danger)' }} aria-hidden="true" />}
        title="Verification failed"
        subtitle={message || 'The verification link is invalid or has expired.'}
      >
        {isAuthenticated && (
          <>
            <button
              type="button"
              className="authx-btn authx-btn-primary authx-btn-block"
              onClick={handleResend}
              disabled={resendState === 'sending' || cooldown > 0}
            >
              {resendState === 'sending' ? (
                <>
                  <span className="authx-spinner" aria-hidden="true" />
                  Sending…
                </>
              ) : cooldown > 0 ? (
                <>
                  <RotateCcw className="h-4 w-4" aria-hidden="true" />
                  Resend available in {cooldown}s
                </>
              ) : (
                <>
                  <MailWarning className="h-4 w-4" aria-hidden="true" />
                  Resend verification email
                </>
              )}
            </button>
            {resendState === 'sent' && (
              <p className="authx-help" role="status">
                A fresh verification email is on its way. Check your inbox and spam folder.
              </p>
            )}
            {resendState === 'error' && (
              <p className="authx-error" role="alert" style={{ justifyContent: 'center' }}>
                We couldn't send the email right now. Please try again in a few minutes.
              </p>
            )}
          </>
        )}
        <Link to="/login" className="authx-btn authx-btn-outline authx-btn-block" style={{ textDecoration: 'none' }}>
          Go to sign in
        </Link>
        <Link to="/" className="authx-btn authx-btn-ghost authx-btn-block" style={{ textDecoration: 'none' }}>
          Return to AfriTech Bridge
        </Link>
      </StatePanel>
    </AuthLayout>
  );
}
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Mail, ArrowLeft, ArrowRight, MailCheck } from 'lucide-react';
import { authService } from '../../services/auth';
import { toUserMessage, isNetworkError, GENERIC_NETWORK_ERROR } from '../../utils/errors';
import AuthLayout from '../../components/auth/AuthLayout';
import AuthAlert from '../../components/auth/AuthAlert';
import { AuthTextInput, AuthSubmitButton } from '../../components/auth/AuthFields';

const forgotPasswordSchema = z.object({
  email: z.string()
    .min(1, 'Email address is required')
    .email('Please enter a valid email address')
});

const ForgotPassword = () => {
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSubmitted, setIsSubmitted] = useState(false);
  const [submittedEmail, setSubmittedEmail] = useState('');
  const [error, setError] = useState('');
  const [deliveryFailed, setDeliveryFailed] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors }
  } = useForm({
    resolver: zodResolver(forgotPasswordSchema)
  });

  const onSubmit = async (data) => {
    setIsSubmitting(true);
    setError('');
    setDeliveryFailed(false);

    try {
      const response = await authService.forgotPassword(data.email);

      // Privacy: the response never reveals whether the account exists, and
      // neither does the UI. The only signal we act on is a server-reported
      // email-delivery failure for an existing account, shown as a generic
      // retry hint that does not confirm account existence beyond what the
      // user already knows (they typed the address).
      setSubmittedEmail(data.email);
      setDeliveryFailed(
        response && Object.prototype.hasOwnProperty.call(response, 'email_sent')
          ? response.email_sent === false
          : false
      );
      setIsSubmitted(true);
    } catch (err) {
      // Never surface transport details; collapse to a generic message.
      setError(isNetworkError(err) ? GENERIC_NETWORK_ERROR : toUserMessage(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isSubmitted) {
    return (
      <AuthLayout
        eyebrow="Password recovery"
        brandTitle={(
          <>
            Recovery is a short <em>crossing</em>.
          </>
        )}
        brandSubtitle="Reset links expire automatically after one hour, so every journey across the bridge stays protected."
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
            <MailCheck className="h-6 w-6" aria-hidden="true" />
          </div>

          <h2 className="authx-card-title">Check your email</h2>
          <p className="authx-card-sub">
            If an account exists for <strong style={{ color: 'var(--ax-ink)' }}>{submittedEmail}</strong>,
            a password reset link is on its way. The link expires in one hour.
          </p>

          {deliveryFailed && (
            <div style={{ marginTop: 16 }}>
              <AuthAlert variant="warn">
                We couldn't confirm email delivery just now. Please check your spam folder or try again in a few minutes.
              </AuthAlert>
            </div>
          )}

          <div style={{ marginTop: 24, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <button
              type="button"
              className="authx-btn authx-btn-outline authx-btn-block"
              onClick={() => {
                setIsSubmitted(false);
                setDeliveryFailed(false);
              }}
            >
              Didn't receive it? Try again
            </button>
            <Link to="/login" className="authx-btn authx-btn-ghost authx-btn-block" style={{ textDecoration: 'none' }}>
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to sign in
            </Link>
          </div>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      eyebrow="Password recovery"
      brandTitle={(
        <>
          Everyone deserves the way <em>back</em>.
        </>
      )}
      brandSubtitle="Enter the email tied to your account and we'll send a secure, single-use link to reset your password."
    >
      <div className="authx-card">
        <h2 className="authx-card-title">Forgot your password?</h2>
        <p className="authx-card-sub">No worries — reset instructions are on the way.</p>

        <div style={{ marginTop: 22 }}>
          {error && <AuthAlert variant="error">{error}</AuthAlert>}

          <form onSubmit={handleSubmit(onSubmit)} noValidate>
            <AuthTextInput
              label="Email address"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              icon={Mail}
              required
              error={errors.email?.message}
              help="We'll only email this address a reset link — nothing else."
              {...register('email')}
            />

            <div style={{ marginTop: 24 }}>
              <AuthSubmitButton loading={isSubmitting} loadingText="Sending link…">
                Send reset link
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </AuthSubmitButton>
            </div>
          </form>
        </div>

        <div className="authx-divider">Remembered it?</div>

        <Link to="/login" className="authx-btn authx-btn-outline authx-btn-block" style={{ textDecoration: 'none' }}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to sign in
        </Link>

        <p className="authx-footnote">
          Need a hand? Contact{' '}
          <a href="mailto:support@afritechbridge.online">support@afritechbridge.online</a>
        </p>
      </div>
    </AuthLayout>
  );
};

export default ForgotPassword;
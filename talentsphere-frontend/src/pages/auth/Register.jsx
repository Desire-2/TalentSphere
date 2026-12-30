import { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import {
  Users,
  Building2,
  Mail,
  ArrowRight,
  ArrowLeft,
  Check,
  BriefcaseBusiness
} from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import AuthLayout from '../../components/auth/AuthLayout';
import AuthAlert from '../../components/auth/AuthAlert';
import {
  AuthTextInput,
  AuthPasswordInput,
  AuthSelect,
  AuthTextarea,
  AuthCheckbox,
  AuthSection,
  AuthSubmitButton
} from '../../components/auth/AuthFields';
import {
  getAndClearIntendedDestination,
  getPostLoginRedirect,
  extractReturnUrl
} from '../../utils/redirectUtils';

/* ------------------------------------------------------------------ */
/* Validation — mirrors the backend contract in /api/auth/register.    */
/* ------------------------------------------------------------------ */

const baseSchema = z.object({
  first_name: z.string().min(2, 'First name must be at least 2 characters'),
  last_name: z.string().min(2, 'Last name must be at least 2 characters'),
  email: z.string().min(1, 'Email address is required').email('Please enter a valid email address'),
  password: z.string()
    .min(8, 'Password must be at least 8 characters')
    .regex(/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)/, 'Password must contain an uppercase letter, a lowercase letter and a number'),
  role: z.enum(['job_seeker', 'employer'], { message: 'Please choose how you will join' }),
  phone: z.string().optional().or(z.literal('')),
  confirm_password: z.string().min(1, 'Please confirm your password'),
  terms_accepted: z.boolean().refine((val) => val === true, {
    message: 'You must accept the terms and conditions'
  })
});

const jobSeekerSchema = baseSchema.extend({
  desired_position: z.string().optional().or(z.literal('')),
  years_of_experience: z.number().min(0).max(60).optional().or(z.literal('')),
  education_level: z.string().optional().or(z.literal('')),
  skills: z.string().optional().or(z.literal(''))
});

const employerSchema = baseSchema.extend({
  job_title: z.string().min(1, 'Job title is required'),
  department: z.string().optional().or(z.literal('')),
  work_phone: z.string().optional().or(z.literal('')),
  work_email: z.string().optional().or(z.literal('')).refine(
    (val) => !val || z.string().email().safeParse(val).success,
    'Please enter a valid work email'
  ),
  hiring_authority: z.boolean().optional().default(false),
  company_name: z.string().optional().or(z.literal('')),
  industry: z.string().optional().or(z.literal('')),
  company_size: z.string().optional().or(z.literal(''))
});

const getSchema = (role) => {
  const schema = role === 'employer' ? employerSchema : role === 'job_seeker' ? jobSeekerSchema : baseSchema;
  return schema.superRefine((data, ctx) => {
    if (data.confirm_password !== data.password) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Passwords do not match',
        path: ['confirm_password']
      });
    }
  });
};

const INDUSTRIES = [
  ['technology', 'Technology'],
  ['healthcare', 'Healthcare'],
  ['finance', 'Finance'],
  ['education', 'Education'],
  ['retail', 'Retail'],
  ['manufacturing', 'Manufacturing'],
  ['construction', 'Construction'],
  ['transportation', 'Transportation'],
  ['energy', 'Energy'],
  ['agriculture', 'Agriculture'],
  ['media', 'Media & Entertainment'],
  ['nonprofit', 'Non-profit'],
  ['other', 'Other']
];

const COMPANY_SIZES = [
  ['1-10 employees', '1–10 people'],
  ['11-50 employees', '11–50 people'],
  ['51-200 employees', '51–200 people'],
  ['201-500 employees', '201–500 people'],
  ['501-1000 employees', '501–1000 people'],
  ['1000+ employees', '1000+ people']
];

const EDUCATION_LEVELS = [
  ['high_school', 'High school'],
  ['associate', "Associate degree"],
  ['bachelor', "Bachelor's degree"],
  ['master', "Master's degree"],
  ['phd', 'PhD'],
  ['certification', 'Professional certification'],
  ['other', 'Other']
];

const STEP_1_FIELDS = ['role', 'first_name', 'last_name', 'email', 'password', 'confirm_password', 'terms_accepted'];

const Register = () => {
  const [currentStep, setCurrentStep] = useState(1);
  const [marketingConsent, setMarketingConsent] = useState(false);

  const { register: registerUser, isLoading, error, clearError } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  const getRedirectDestination = (user) => {
    const storedDestination = getAndClearIntendedDestination();
    let stateDestination = location.state?.from;

    if (typeof stateDestination === 'string') {
      stateDestination = { pathname: stateDestination, search: '' };
    }

    const urlReturnTo = extractReturnUrl(location);

    let intendedDestination = null;

    if (storedDestination) {
      intendedDestination = storedDestination;
    } else if (stateDestination?.pathname) {
      intendedDestination = {
        pathname: stateDestination.pathname,
        search: stateDestination.search || '',
        state: stateDestination.state || null
      };
    } else if (urlReturnTo) {
      try {
        const url = new URL(urlReturnTo, window.location.origin);
        intendedDestination = { pathname: url.pathname, search: url.search, state: null };
      } catch {
        // Unparseable return URL — fall back to the role default below.
      }
    }

    const redirect = getPostLoginRedirect(user || {}, intendedDestination, '/dashboard');

    return {
      pathname: redirect.pathname,
      search: redirect.search || '',
      ...(redirect.state ? { state: redirect.state } : {})
    };
  };

  const {
    register,
    handleSubmit,
    watch,
    trigger,
    setValue,
    formState: { errors }
  } = useForm({
    // The schema is selected from the values being validated, so the role
    // chosen in step 1 determines exactly the field set the backend expects.
    resolver: (values, context, options) =>
      zodResolver(getSchema(values.role))(values, context, options),
    defaultValues: {
      role: '',
      terms_accepted: false,
      hiring_authority: false
    },
    mode: 'onSubmit'
  });

  const selectedRole = watch('role');
  const watchedPassword = watch('password');

  const loginLinkState = (() => {
    const fromState = location.state?.from;
    const returnTo = extractReturnUrl(location);
    const payload = {};
    const formattedFrom = typeof fromState === 'string' ? { pathname: fromState } : fromState;
    if (formattedFrom) payload.from = formattedFrom;
    if (returnTo) payload.returnTo = returnTo;
    return Object.keys(payload).length ? payload : undefined;
  })();

  const goToStep2 = async (event) => {
    event.preventDefault();
    const isValid = await trigger(STEP_1_FIELDS);
    if (isValid) {
      setCurrentStep(2);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  const onSubmit = async (data) => {
    try {
      clearError();

      // Company details beyond the essentials are collected during employer
      // onboarding; send only what this form actually gathers.
      const cleanedData = Object.fromEntries(
        Object.entries(data).map(([key, value]) => [key, value === '' ? null : value])
      );
      cleanedData.marketing_consent = marketingConsent;

      const response = await registerUser(cleanedData);

      const latestUser = response?.user || useAuthStore.getState().user;
      const redirectDestination = getRedirectDestination(latestUser);

      navigate(redirectDestination.pathname + (redirectDestination.search || ''), {
        replace: true,
        ...(redirectDestination.state ? { state: redirectDestination.state } : {})
      });
    } catch (registerError) {
      // The user-safe message is surfaced by the store; keep raw details out
      // of the production console.
      if (import.meta.env.DEV) console.error('Registration failed:', registerError);
    }
  };

  return (
    <AuthLayout
      wide
      topAlign
      eyebrow="Create your account"
      brandTitle={(
        <>
          Build your <em>career path</em> with clarity.
        </>
      )}
      brandSubtitle="Join AfriTech Bridge to discover opportunities, track applications, and use an AI career agent grounded in your real profile."
    >
      <div className="authx-card authx-card-wide">
        <h2 className="authx-card-title">
          {currentStep === 1 ? 'Create your account' : 'Your professional details'}
        </h2>
        <p className="authx-card-sub">
          {currentStep === 1
            ? 'Start with the essentials — it takes about a minute.'
            : selectedRole === 'employer'
              ? 'Your job title is required — everything else helps us set up your hiring workspace and can be added later.'
              : 'Optional details that sharpen your matches. You can complete these later from your profile.'}
        </p>

        {/* Steps */}
        <div className="authx-steps" aria-label="Registration progress">
          <button
            type="button"
            className={`authx-step${currentStep > 1 ? ' authx-step-btn' : ''}`}
            data-state={currentStep === 1 ? 'current' : 'done'}
            onClick={() => currentStep > 1 && setCurrentStep(1)}
            aria-current={currentStep === 1 ? 'step' : undefined}
          >
            <span className="authx-step-num">
              {currentStep > 1 ? <Check className="h-3 w-3" aria-hidden="true" /> : '1'}
            </span>
            Account
          </button>
          <span className="authx-step-line" aria-hidden="true" />
          <span
            className="authx-step"
            data-state={currentStep === 2 ? 'current' : ''}
            aria-current={currentStep === 2 ? 'step' : undefined}
          >
            <span className="authx-step-num">2</span>
            Details
          </span>
        </div>

        {error && <AuthAlert variant="error">{error}</AuthAlert>}

        <form onSubmit={currentStep === 1 ? goToStep2 : handleSubmit(onSubmit)} noValidate>
          {currentStep === 1 && (
            <div>
              {/* Role */}
              <div className="authx-field">
                <span className="authx-label" id="role-label">
                  <span>
                    I am joining as<span className="authx-label-req" aria-hidden="true">*</span>
                  </span>
                </span>
                <div className="authx-choices" role="radiogroup" aria-labelledby="role-label">
                  <label className="authx-choice">
                    <input
                      type="radio"
                      value="job_seeker"
                      checked={selectedRole === 'job_seeker'}
                      onChange={() => setValue('role', 'job_seeker', { shouldValidate: true })}
                      aria-invalid={errors.role ? 'true' : undefined}
                    />
                    <span className="authx-choice-icon"><Users className="h-4.5 w-4.5" aria-hidden="true" /></span>
                    <span>
                      <span className="authx-choice-title">Job seeker</span>
                      <span className="authx-choice-desc" style={{ display: 'block' }}>Find opportunities and grow your career</span>
                    </span>
                    <Check className="authx-choice-tick h-4 w-4" aria-hidden="true" />
                  </label>
                  <label className="authx-choice">
                    <input
                      type="radio"
                      value="employer"
                      checked={selectedRole === 'employer'}
                      onChange={() => setValue('role', 'employer', { shouldValidate: true })}
                      aria-invalid={errors.role ? 'true' : undefined}
                    />
                    <span className="authx-choice-icon authx-choice-icon-orange"><Building2 className="h-4.5 w-4.5" aria-hidden="true" /></span>
                    <span>
                      <span className="authx-choice-title">Employer</span>
                      <span className="authx-choice-desc" style={{ display: 'block' }}>Hire talent and manage opportunities</span>
                    </span>
                    <Check className="authx-choice-tick h-4 w-4" aria-hidden="true" />
                  </label>
                </div>
                {errors.role && (
                  <p className="authx-error" role="alert">{errors.role.message}</p>
                )}
              </div>

              {/* Name */}
              <div className="authx-grid-2">
                <AuthTextInput
                  label="First name"
                  required
                  autoComplete="given-name"
                  placeholder="First name"
                  error={errors.first_name?.message}
                  {...register('first_name')}
                />
                <AuthTextInput
                  label="Last name"
                  required
                  autoComplete="family-name"
                  placeholder="Last name"
                  error={errors.last_name?.message}
                  {...register('last_name')}
                />
              </div>

              <AuthTextInput
                label="Email address"
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
                icon={Mail}
                error={errors.email?.message}
                {...register('email')}
              />

              <div className="authx-grid-2">
                <AuthPasswordInput
                  label="Password"
                  required
                  autoComplete="new-password"
                  placeholder="Create a password"
                  strengthValue={watchedPassword}
                  showStrength
                  showRequirements
                  error={errors.password?.message}
                  {...register('password')}
                />
                <AuthPasswordInput
                  label="Confirm password"
                  required
                  autoComplete="new-password"
                  placeholder="Re-enter password"
                  error={errors.confirm_password?.message}
                  {...register('confirm_password')}
                />
              </div>

              <AuthTextInput
                label="Phone number"
                type="tel"
                autoComplete="tel"
                placeholder="+254 700 000 000"
                error={errors.phone?.message}
                {...register('phone')}
              />

              {/* Consents */}
              <div style={{ marginTop: 4 }}>
                <AuthCheckbox error={errors.terms_accepted?.message} {...register('terms_accepted')}>
                  I agree to the{' '}
                  <a href="https://afritechbridge.online/terms" target="_blank" rel="noreferrer">Terms of Service</a>{' '}
                  and{' '}
                  <a href="https://afritechbridge.online/privacy" target="_blank" rel="noreferrer">Privacy Policy</a>.
                </AuthCheckbox>
                <AuthCheckbox checked={marketingConsent} onChange={(event) => setMarketingConsent(event.target.checked)}>
                  Send me occasional product updates and opportunity alerts.
                </AuthCheckbox>
              </div>

              <div className="authx-divider">Already have an account?</div>

              <div className="authx-row" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center' }}>
                <Link to="/login" state={loginLinkState} className="authx-link" style={{ fontSize: 13.5 }}>
                  Sign in instead
                </Link>
                <button type="submit" className="authx-btn authx-btn-primary">
                  Continue
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          {currentStep === 2 && (
            <div>
              {selectedRole === 'employer' ? (
                <>
                  <AuthSection title="Your role" note="Required by employers signing in for the first time" />
                  <div className="authx-grid-2">
                    <AuthTextInput
                      label="Job title"
                      required
                      placeholder="e.g. HR Manager"
                      error={errors.job_title?.message}
                      {...register('job_title')}
                    />
                    <AuthTextInput
                      label="Department"
                      placeholder="e.g. Human Resources"
                      {...register('department')}
                    />
                    <AuthTextInput
                      label="Work email"
                      type="email"
                      placeholder="name@company.com"
                      error={errors.work_email?.message}
                      {...register('work_email')}
                    />
                    <AuthTextInput
                      label="Work phone"
                      type="tel"
                      placeholder="+254 700 000 000"
                      {...register('work_phone')}
                    />
                  </div>
                  <AuthCheckbox {...register('hiring_authority')}>
                    I have hiring authority in my organization
                  </AuthCheckbox>

                  <div style={{ marginTop: 26 }}>
                    <AuthSection title="Company" note="More company details are collected during onboarding" />
                    <div className="authx-grid-2">
                      <AuthTextInput
                        label="Company name"
                        placeholder="Company name"
                        {...register('company_name')}
                      />
                      <AuthSelect label="Industry" {...register('industry')}>
                        <option value="">Select industry</option>
                        {INDUSTRIES.map(([value, label]) => (
                          <option key={value} value={value}>{label}</option>
                        ))}
                      </AuthSelect>
                      <AuthSelect label="Company size" {...register('company_size')}>
                        <option value="">Select size</option>
                        {COMPANY_SIZES.map(([value, label]) => (
                          <option key={value} value={value}>{label}</option>
                        ))}
                      </AuthSelect>
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <AuthSection title="Career profile" note="All optional — complete later for sharper matches" />
                  <div className="authx-grid-2">
                    <AuthTextInput
                      label="Desired role"
                      placeholder="e.g. Software Developer"
                      {...register('desired_position')}
                    />
                    <AuthTextInput
                      label="Years of experience"
                      type="number"
                      min="0"
                      max="60"
                      placeholder="0"
                      inputMode="numeric"
                      {...register('years_of_experience', { setValueAs: (v) => (v === '' ? '' : Number(v)) })}
                    />
                    <AuthSelect label="Education level" {...register('education_level')}>
                      <option value="">Select education level</option>
                      {EDUCATION_LEVELS.map(([value, label]) => (
                        <option key={value} value={value}>{label}</option>
                      ))}
                    </AuthSelect>
                  </div>
                  <AuthTextarea
                    label="Skills"
                    placeholder="e.g. JavaScript, React, Node.js"
                    help="Separate skills with commas."
                    rows={3}
                    {...register('skills')}
                  />
                </>
              )}

              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', marginTop: 26 }}>
                <button
                  type="button"
                  className="authx-btn authx-btn-outline authx-btn-sm"
                  onClick={() => setCurrentStep(1)}
                >
                  <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                  Back
                </button>
                <div style={{ flex: '1 1 220px', maxWidth: 320 }}>
                  <AuthSubmitButton loading={isLoading} loadingText="Creating account…">
                    Create account
                    <BriefcaseBusiness className="h-4 w-4" aria-hidden="true" />
                  </AuthSubmitButton>
                </div>
              </div>
            </div>
          )}
        </form>

        <p className="authx-footnote">
          By creating an account you agree to our{' '}
          <a href="https://afritechbridge.online/terms" target="_blank" rel="noreferrer">Terms</a>{' '}
          and{' '}
          <a href="https://afritechbridge.online/privacy" target="_blank" rel="noreferrer">Privacy Policy</a>.
        </p>
      </div>
    </AuthLayout>
  );
};

export default Register;
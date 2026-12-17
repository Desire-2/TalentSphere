import { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { Checkbox } from '@/components/ui/checkbox';
import { Badge } from '@/components/ui/badge';
import { Progress } from '@/components/ui/progress';
import { Separator } from '@/components/ui/separator';
import { 
  Briefcase, 
  Eye, 
  EyeOff, 
  Loader2, 
  Users, 
  Building, 
  MapPin, 
  Phone, 
  Globe, 
  Mail,
  Upload,
  CheckCircle2,
  AlertCircle,
  Info,
  ArrowRight,
  ArrowLeft,
  Calendar,
  Star,
  Shield,
  Camera,
  Sparkles,
  Zap,
  Award,
  TrendingUp,
  Heart,
  Lock,
  MousePointer,
  ChevronDown,
  HelpCircle,
  Rocket,
  Target,
  Crown,
  Gift,
  User,
  UserCircle,
  X
} from 'lucide-react';
import { useAuthStore } from '../../stores/authStore';
import apiService from '../../services/api';
import {
  getAndClearIntendedDestination,
  getPostLoginRedirect,
  extractReturnUrl
} from '../../utils/redirectUtils';

const baseSchema = z.object({
  first_name: z.string().min(2, 'First name must be at least 2 characters'),
  last_name: z.string().min(2, 'Last name must be at least 2 characters'),
  email: z.string().email('Please enter a valid email address'),
  password: z.string()
    .min(8, 'Password must be at least 8 characters')
    .regex(/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)/, 'Password must contain at least one uppercase letter, one lowercase letter, and one number'),
  role: z.enum(['job_seeker', 'employer'], {
    required_error: 'Please select your role'
  }),
  phone: z.string().optional().or(z.literal('')),
  confirm_password: z.string().min(1, 'Please confirm your password'),
  terms_accepted: z.boolean().refine(val => val === true, {
    message: 'You must accept the terms and conditions'
  })
});

const jobSeekerSchema = baseSchema.extend({
  desired_position: z.string().optional().or(z.literal('')),
  years_of_experience: z.number().min(0).optional().or(z.literal('')),
  education_level: z.string().optional().or(z.literal('')),
  skills: z.string().optional().or(z.literal(''))
});

const employerSchema = baseSchema.extend({
  // Personal/Professional Info
  job_title: z.string().min(1, 'Job title is required'),
  department: z.string().optional().or(z.literal('')),
  work_phone: z.string().optional().or(z.literal('')),
  work_email: z.string().optional().or(z.literal('')),
  hiring_authority: z.boolean().optional().default(false),
  
  // Company Info
  company_name: z.string().optional().or(z.literal('')),
  company_website: z.string().optional().or(z.literal('')),
  company_email: z.string().optional().or(z.literal('')),
  company_phone: z.string().optional().or(z.literal('')),
  company_description: z.string().optional().or(z.literal('')),
  industry: z.string().optional().or(z.literal('')),
  company_size: z.string().optional().or(z.literal('')),
  company_type: z.string().optional().or(z.literal('')),
  founded_year: z.number().optional().or(z.literal('')),
  
  // Address
  address_line1: z.string().optional().or(z.literal('')),
  city: z.string().optional().or(z.literal('')),
  state: z.string().optional().or(z.literal('')),
  country: z.string().optional().or(z.literal('')),
  postal_code: z.string().optional().or(z.literal(''))
});

const getSchema = (role) => {
  let schema;
  if (role === 'employer') {
    schema = employerSchema;
  } else if (role === 'job_seeker') {
    schema = jobSeekerSchema;
  } else {
    schema = baseSchema;
  }
  return schema.superRefine((data, ctx) => {
    if (data.confirm_password !== data.password) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Passwords do not match',
        path: ['confirm_password'],
      });
    }
  });
};

const Register = () => {
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [currentStep, setCurrentStep] = useState(1);
  const [profilePicture, setProfilePicture] = useState(null);
  const [profilePictureUrl, setProfilePictureUrl] = useState('');
  const [agreedToMarketing, setAgreedToMarketing] = useState(false);
  const [isAnimating, setIsAnimating] = useState(false);
  const [focusedField, setFocusedField] = useState(null);
  const [hoveredRole, setHoveredRole] = useState(null);
  const [passwordStrength, setPasswordStrength] = useState(0);
  const [showTooltips, setShowTooltips] = useState({});
  const [typingTimer, setTypingTimer] = useState(null);
  
  const { register: registerUser, updateProfile, isLoading, error, clearError } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  const getRedirectDestination = (user) => {
    const storedDestination = getAndClearIntendedDestination();
    let stateDestination = location.state?.from;

    if (typeof stateDestination === 'string') {
      stateDestination = {
        pathname: stateDestination,
        search: ''
      };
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
        intendedDestination = {
          pathname: url.pathname,
          search: url.search,
          state: null
        };
      } catch (parseError) {
        console.warn('Unable to parse return URL on registration:', urlReturnTo, parseError);
      }
    }

    const resolvedUser = user || {};
    const redirect = getPostLoginRedirect(resolvedUser, intendedDestination, '/dashboard');

    return {
      pathname: redirect.pathname,
      search: redirect.search || '',
      ...(redirect.state ? { state: redirect.state } : {})
    };
  };

  const getRedirectMessage = () => {
    const urlReturnTo = extractReturnUrl(location);

    if (urlReturnTo && urlReturnTo !== '/dashboard') {
      try {
        const url = new URL(urlReturnTo, window.location.origin);
        return `You'll be redirected to ${url.pathname} after creating your account.`;
      } catch (parseError) {
        console.warn('Unable to parse return URL for message:', urlReturnTo, parseError);
      }
    }

    const fromState = location.state?.from;
    const fromPathname = typeof fromState === 'string'
      ? fromState
      : fromState?.pathname;

    if (fromPathname && fromPathname !== '/dashboard') {
      return `You'll be redirected to ${fromPathname} after creating your account.`;
    }

    return null;
  };

  const redirectMessage = getRedirectMessage();

  const {
    register,
    handleSubmit,
    watch,
    trigger,
    setValue,
    formState: { errors },
    reset
  } = useForm({
    resolver: zodResolver(baseSchema),
    defaultValues: {
      role: '',
      terms_accepted: false,
      hiring_authority: false,
      years_of_experience: 0,
      founded_year: new Date().getFullYear()
    },
    mode: 'onChange'
  });

  const selectedRole = watch('role');
  const watchedEmail = watch('email');
  const watchedPassword = watch('password');
  const watchedFirstName = watch('first_name');
  const watchedLastName = watch('last_name');
  
  // Update resolver when role changes
  useEffect(() => {
    if (selectedRole) {
      // Get current form data
      const currentData = watch();
      // Update the form with the new schema but preserve current data
      const newSchema = getSchema(selectedRole);
      reset(currentData, { 
        resolver: zodResolver(newSchema),
        keepValues: true,
        keepErrors: false
      });
    }
  }, [selectedRole, reset, watch]);

  const industries = [
    'Technology', 'Healthcare', 'Finance', 'Education', 'Retail',
    'Manufacturing', 'Construction', 'Transportation', 'Entertainment',
    'Food & Beverage', 'Real Estate', 'Consulting', 'Non-profit', 'Other'
  ];

  const companySizes = [
    '1-10 employees', '11-50 employees', '51-200 employees', 
    '201-500 employees', '501-1000 employees', '1000+ employees'
  ];

  const companyTypes = [
    'Startup', 'Private Company', 'Public Company', 
    'Non-profit', 'Government', 'Agency', 'Freelance'
  ];

  const educationLevels = [
    'High School', 'Associate Degree', 'Bachelor\'s Degree',
    'Master\'s Degree', 'PhD', 'Professional Certification', 'Other'
  ];

  const handleProfilePictureChange = (e) => {
    const file = e.target.files[0];
    if (file) {
      setProfilePicture(file);
      const reader = new FileReader();
      reader.onloadend = () => {
        setProfilePictureUrl(reader.result);
      };
      reader.readAsDataURL(file);
    }
  };

  // Enhanced password strength calculation
  const calculatePasswordStrength = (password) => {
    if (!password) return 0;
    let strength = 0;
    
    // Length check
    if (password.length >= 8) strength += 20;
    if (password.length >= 12) strength += 10;
    
    // Character variety
    if (/[a-z]/.test(password)) strength += 20;
    if (/[A-Z]/.test(password)) strength += 20;
    if (/\d/.test(password)) strength += 20;
    if (/[^A-Za-z0-9]/.test(password)) strength += 10;
    
    return Math.min(strength, 100);
  };

  // Watch for password changes and update strength
  useEffect(() => {
    const subscription = watch((value) => {
      if (value.password) {
        const strength = calculatePasswordStrength(value.password);
        setPasswordStrength(strength);
      }
    });
    return () => subscription.unsubscribe();
  }, [watch]);

  // Smooth animations
  const handleStepTransition = (newStep) => {
    setIsAnimating(true);
    setTimeout(() => {
      setCurrentStep(newStep);
      setIsAnimating(false);
    }, 150);
  };

  // Enhanced field focus handling
  const handleFieldFocus = (fieldName) => {
    setFocusedField(fieldName);
    
    // Clear any existing timer
    if (typingTimer) {
      clearTimeout(typingTimer);
    }
    
    // Set a timer to hide focus after inactivity
    const timer = setTimeout(() => {
      setFocusedField(null);
    }, 5000);
    setTypingTimer(timer);
  };

  const toggleTooltip = (field) => {
    setShowTooltips(prev => ({
      ...prev,
      [field]: !prev[field]
    }));
  };

  const calculateProgress = () => {
    const requiredFields = selectedRole === 'employer' ? 
      ['role', 'first_name', 'last_name', 'email', 'password', 'job_title'] :
      ['role', 'first_name', 'last_name', 'email', 'password'];
    
    const filledFields = requiredFields.filter(field => {
      const value = watch(field);
      return value !== undefined && value !== '' && value !== null;
    });

    return Math.round((filledFields.length / requiredFields.length) * 100);
  };

  const canProceedToStep2 = () => {
    const basicFields = ['role', 'first_name', 'last_name', 'email', 'password'];
    const hasValues = basicFields.every(field => {
      const value = watch(field);
      return value !== undefined && value !== '' && value !== null;
    });
    const termsAccepted = watch('terms_accepted');
    const hasNoErrors = !errors.role && !errors.first_name && !errors.last_name && !errors.email && !errors.password && !errors.terms_accepted;
    return hasValues && termsAccepted && hasNoErrors;
  };

  const nextStep = async () => {
    const isValid = await trigger(['role', 'first_name', 'last_name', 'email', 'password', 'terms_accepted']);
    if (isValid) {
      setCurrentStep(2);
    }
  };

  const canSubmitForm = () => {
    if (selectedRole === 'employer') {
      const employerFields = ['role', 'first_name', 'last_name', 'email', 'password', 'job_title'];
      return employerFields.every(field => {
        const value = watch(field);
        return value !== undefined && value !== '' && value !== null;
      }) && watch('terms_accepted');
    } else if (selectedRole === 'job_seeker') {
      const jobSeekerFields = ['role', 'first_name', 'last_name', 'email', 'password'];
      return jobSeekerFields.every(field => {
        const value = watch(field);
        return value !== undefined && value !== '' && value !== null;
      }) && watch('terms_accepted');
    }
    return false;
  };

  const prevStep = () => {
    setCurrentStep(1);
  };

  const onSubmit = async (data) => {
    try {
      clearError();
      
      
      // Add marketing consent
      data.marketing_consent = agreedToMarketing;
      
      // Basic validation for required fields
      if (data.role === 'employer') {
        
        // Get the latest values directly from the form
        const formValues = {
          job_title: watch('job_title'),
          company_name: watch('company_name'),
          industry: watch('industry'),
          company_size: watch('company_size'),
          company_type: watch('company_type')
        };
        
        
        // Update data with latest form values
        Object.assign(data, formValues);
        
        
        // Company details are collected during onboarding, only job_title is required here.
        const requiredFields = ['job_title'];
        const missingFields = requiredFields.filter(field => !data[field] || data[field] === '');
        
        if (missingFields.length > 0) {
          // Company details are collected during onboarding; only job_title is required here.
        }
      }
      
      // Clean up the data - remove empty strings and convert them to null
      const cleanedData = Object.fromEntries(
        Object.entries(data).map(([key, value]) => [
          key, 
          value === '' ? null : value
        ])
      );

      // Profile picture file is uploaded to Vercel Blob after registration succeeds.
      if (cleanedData.profile_picture) {
        delete cleanedData.profile_picture;
      }
      
      
      const response = await registerUser(cleanedData);

      if (profilePicture) {
        try {
          const uploadResponse = await apiService.uploadImage(profilePicture, 'profile_picture');
          if (uploadResponse?.url) {
            await updateProfile({ profile_picture: uploadResponse.url });
          }
        } catch (uploadError) {
          console.error('Failed to upload profile picture after registration:', uploadError);
        }
      }

      const latestUser = response?.user || useAuthStore.getState().user;

      const redirectDestination = getRedirectDestination(latestUser);

      navigate(redirectDestination.pathname + (redirectDestination.search || ''), {
        replace: true,
        ...(redirectDestination.state ? { state: redirectDestination.state } : {})
      });
    } catch (error) {
      console.error('💥 Registration error:', error);
    }
  };

  const getStepTitle = () => {
    if (currentStep === 1) return "Basic Information";
    if (currentStep === 2 && selectedRole === 'employer') return "Professional & Company Details";
    if (currentStep === 2 && selectedRole === 'job_seeker') return "Professional Details";
    return "Registration";
  };

  const getStepDescription = () => {
    if (currentStep === 1) return "Let's start with your basic information";
    if (currentStep === 2 && selectedRole === 'employer') return "Tell us about your role and company";
    if (currentStep === 2 && selectedRole === 'job_seeker') return "Help us understand your career goals";
    return "";
  };

  return (
    <div className="atlas-ui min-h-screen bg-[#F6F6F4] text-[#101319]">
      <div className="mx-auto grid min-h-screen w-full max-w-[1280px] lg:grid-cols-[0.95fr_1.05fr]">
        {/* Left panel */}
        <div className="relative hidden overflow-hidden border-r border-white/10 bg-[#0B1C3A] p-10 text-white lg:flex lg:flex-col lg:justify-between xl:p-14">
          <div className="pointer-events-none absolute inset-0">
            <div className="absolute -right-24 -top-24 h-72 w-72 rounded-full bg-[#3ECFB2]/12 blur-3xl" />
            <div className="absolute bottom-0 left-0 h-64 w-64 rounded-full bg-[#F07C2E]/10 blur-3xl" />
            <div className="absolute inset-0 opacity-[0.06]" style={{ backgroundImage: 'linear-gradient(#fff 1px, transparent 1px), linear-gradient(90deg, #fff 1px, transparent 1px)', backgroundSize: '56px 56px' }} />
          </div>
          <div className="relative">
            <Link to="/" className="inline-flex items-center gap-3 text-white no-underline">
              <img src="/logo-192.png" alt="AfriTech Bridge" className="h-10 w-10 rounded-[10px] bg-white object-contain p-1" />
              <span className="flex flex-col leading-none">
                <span className="font-['Inter_Tight',Inter,sans-serif] text-[17px] font-semibold tracking-[-0.03em]">AfriTech <span className="text-[#3ECFB2]">Bridge</span></span>
                <span className="mt-1 text-[10px] font-semibold uppercase tracking-[0.18em] text-white/55">Opportunities</span>
              </span>
            </Link>

            <p className="mb-5 mt-16 inline-flex items-center gap-2 rounded-full border border-white/15 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-[#3ECFB2]">Create your account</p>
            <h1 className="font-['Inter_Tight',Inter,sans-serif] mt-5 max-w-[560px] text-[clamp(2.4rem,4.5vw,3.25rem)] font-medium leading-[1.03] tracking-[-0.035em] text-white">
              Build your <span className="text-[#3ECFB2]">career path</span> with clarity.
            </h1>
            <p className="mt-6 max-w-[480px] text-[15px] leading-relaxed text-white/65">
              Join AfriTech Bridge to discover opportunities, track applications, and use an AI career agent grounded in your real profile.
            </p>

            <div className="mt-10 space-y-4">
              {[
                ['For job seekers', 'Personalized matching, career profile, documents, and application tracking.'],
                ['For employers', 'Post opportunities and manage hiring from one workspace.'],
                ['Built for trust', 'No fabricated metrics, no fake automation — just clear next steps.'],
              ].map(([title, desc]) => (
                <div key={title} className="flex gap-4 border-t border-white/10 pt-4">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#3ECFB2]" />
                  <div>
                    <p className="text-[14px] font-medium text-white">{title}</p>
                    <p className="mt-1 text-[13px] leading-[1.7] text-white/62">{desc}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <p className="relative text-[12px] text-white/45">© {new Date().getFullYear()} AfriTech Bridge.</p>
        </div>

        {/* Right / form panel */}
        <div className="flex items-start justify-center px-4 py-8 sm:px-8 sm:py-12 lg:overflow-y-auto lg:px-12 lg:py-10">
          <div className="w-full max-w-[620px]">
            <div className="mb-8 flex items-center justify-between lg:hidden">
              <Link to="/" className="inline-flex items-center gap-2.5 text-[#101319] no-underline">
                <img src="/logo-192.png" alt="AfriTech Bridge" className="h-10 w-10 rounded-[10px] object-contain" />
                <span className="font-['Inter_Tight',Inter,sans-serif] text-[17px] font-semibold tracking-[-0.03em]">AfriTech <span className="text-[#1F9C86]">Bridge</span></span>
              </Link>
              <Link to="/login" className="text-[13px] font-medium text-[#2F343D] no-underline hover:text-[#101319]">Sign in</Link>
            </div>

            <p className="atlas-label">Get started</p>
            <h2 className="atlas-display mt-4 text-[clamp(2rem,4vw,3rem)] text-[#101319]">
              Create your <span className="atlas-serif">account</span>
            </h2>
            <p className="mt-3 text-[15px] leading-[1.75] text-[#4D525C]">
              {getStepDescription() || 'It only takes a minute.'}
            </p>

            {/* Progress / steps */}
            <div className="mt-8 flex items-center gap-3">
              {[1, 2].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => { if (s < currentStep) setCurrentStep(s); }}
                  className={`flex items-center gap-2 rounded-full px-3 py-1.5 text-[12px] font-medium transition-colors ${currentStep === s ? 'bg-[#101319] text-white' : currentStep > s ? 'bg-[#EAF8F5] text-[#1F6F6A]' : 'bg-[#ECEAE6] text-[#4D525C]'}`}
                >
                  <span className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] ${currentStep === s ? 'bg-white/15' : currentStep > s ? 'bg-[#3ECFB2]/20' : 'bg-black/5'}`}>
                    {currentStep > s ? <CheckCircle2 className="h-3.5 w-3.5" /> : s}
                  </span>
                  {s === 1 ? 'Basic info' : 'Details'}
                </button>
              ))}
              <span className="ml-auto text-[12px] font-medium text-[#3C414C]">{calculateProgress()}% complete</span>
            </div>
            <div className="mt-3 h-1 overflow-hidden rounded-full bg-[#DDDBD6]">
              <div className="h-full rounded-full bg-[#101319] transition-all duration-500" style={{ width: `${calculateProgress()}%` }} />
            </div>

            {redirectMessage && (
              <Alert className="mt-6 rounded-[14px] border-[#3ECFB2]/25 bg-[#F3FBF9] text-[#1F6F6A]">
                <Info className="h-4 w-4" />
                <AlertDescription>{redirectMessage}</AlertDescription>
              </Alert>
            )}
            {error && (
              <Alert variant="destructive" className="mt-6 rounded-[14px]">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <form onSubmit={handleSubmit(onSubmit)} className="mt-8 space-y-6">
              {currentStep === 1 && (
                <div className="space-y-6">
                  {/* Role */}
                  <div className="space-y-3">
                    <Label className="text-[13px] font-medium text-[#2F343D]">I am joining as <span className="text-[#B85C5C]">*</span></Label>
                    <RadioGroup
                      value={selectedRole || ''}
                      onValueChange={(value) => setValue('role', value)}
                      className="grid grid-cols-1 gap-3 sm:grid-cols-2"
                    >
                      {[
                        { value: 'job_seeker', icon: Users, title: 'Job seeker', desc: 'Find opportunities and grow your career', active: 'border-[#3ECFB2] bg-[#F3FBF9]', iconColor: '#238C8A' },
                        { value: 'employer', icon: Building, title: 'Employer', desc: 'Hire talent and manage opportunities', active: 'border-[#F07C2E] bg-[#FFF8F3]', iconColor: '#C96A2B' },
                      ].map((opt) => (
                        <label
                          key={opt.value}
                          htmlFor={`role-${opt.value}`}
                          className={`relative flex cursor-pointer items-start gap-4 rounded-[16px] border p-4 transition-colors ${selectedRole === opt.value ? opt.active : 'border-[#D2D1CD] bg-white hover:border-[#101319]/35 shadow-[0_1px_0_rgba(16,19,25,0.03)]'}`}
                        >
                          <RadioGroupItem value={opt.value} id={`role-${opt.value}`} className="sr-only" />
                          <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] border border-[#E7E6E2] bg-[#F6F6F4]" style={{ color: opt.iconColor }}>
                            <opt.icon className="h-5 w-5" />
                          </div>
                          <div className="min-w-0 flex-1">
                            <p className="text-[14px] font-medium text-[#101319]">{opt.title}</p>
                            <p className="mt-1 text-[12px] leading-[1.6] text-[#5D6370]">{opt.desc}</p>
                          </div>
                          {selectedRole === opt.value && <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" style={{ color: opt.iconColor }} />}
                        </label>
                      ))}
                    </RadioGroup>
                    <input type="hidden" {...register('role')} value={selectedRole} />
                    {errors.role && <p className="text-[12px] text-[#B85C5C]">{errors.role.message}</p>}
                  </div>

                  {/* Profile picture (optional) */}
                  <div className="flex items-center gap-4">
                    <div className="flex h-16 w-16 items-center justify-center overflow-hidden rounded-full border border-[#D2D1CD] bg-[#F0EFEB]">
                      {profilePictureUrl ? <img src={profilePictureUrl} alt="Profile" className="h-full w-full object-cover" /> : <Camera className="h-5 w-5 text-[#5D6370]" />}
                    </div>
                    <div>
                      <p className="text-[13px] font-medium text-[#101319]">Profile photo <span className="font-normal text-[#5D6370]">(optional)</span></p>
                      <button type="button" onClick={() => document.getElementById('profile-picture').click()} className="mt-1 text-[12px] font-medium text-[#1F9C86] underline underline-offset-2">Upload photo</button>
                      <input id="profile-picture" type="file" accept="image/*" onChange={handleProfilePictureChange} className="hidden" />
                    </div>
                  </div>

                  {/* Name */}
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="first_name" className="text-[13px] font-medium text-[#2F343D]">First name <span className="text-[#B85C5C]">*</span></Label>
                      <Input id="first_name" placeholder="First name" {...register('first_name')} onFocus={() => handleFieldFocus('first_name')} onBlur={() => setFocusedField(null)} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                      {errors.first_name && <p className="text-[12px] text-[#B85C5C]">{errors.first_name.message}</p>}
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="last_name" className="text-[13px] font-medium text-[#2F343D]">Last name <span className="text-[#B85C5C]">*</span></Label>
                      <Input id="last_name" placeholder="Last name" {...register('last_name')} onFocus={() => handleFieldFocus('last_name')} onBlur={() => setFocusedField(null)} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                      {errors.last_name && <p className="text-[12px] text-[#B85C5C]">{errors.last_name.message}</p>}
                    </div>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="email" className="text-[13px] font-medium text-[#2F343D]">Email address <span className="text-[#B85C5C]">*</span></Label>
                    <Input id="email" type="email" autoComplete="email" placeholder="you@example.com" {...register('email')} onFocus={() => handleFieldFocus('email')} onBlur={() => setFocusedField(null)} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                    {errors.email && <p className="text-[12px] text-[#B85C5C]">{errors.email.message}</p>}
                  </div>

                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="password" className="text-[13px] font-medium text-[#2F343D]">Password <span className="text-[#B85C5C]">*</span></Label>
                      <div className="relative">
                        <Input id="password" type={showPassword ? 'text' : 'password'} autoComplete="new-password" placeholder="Create a password" {...register('password')} onFocus={() => handleFieldFocus('password')} onBlur={() => setFocusedField(null)} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 pr-11 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                        <button type="button" onClick={() => setShowPassword(!showPassword)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-[#5D6370] hover:text-[#101319]" aria-label={showPassword ? 'Hide password' : 'Show password'}>
                          {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                      {errors.password && <p className="text-[12px] text-[#B85C5C]">{errors.password.message}</p>}
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="confirm_password" className="text-[13px] font-medium text-[#2F343D]">Confirm password <span className="text-[#B85C5C]">*</span></Label>
                      <div className="relative">
                        <Input id="confirm_password" type={showConfirmPassword ? 'text' : 'password'} autoComplete="new-password" placeholder="Re-enter password" {...register('confirm_password')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 pr-11 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                        <button type="button" onClick={() => setShowConfirmPassword(!showConfirmPassword)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-[#5D6370] hover:text-[#101319]" aria-label={showConfirmPassword ? 'Hide password' : 'Show password'}>
                          {showConfirmPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                      {errors.confirm_password && <p className="text-[12px] text-[#B85C5C]">{errors.confirm_password.message}</p>}
                    </div>
                  </div>

                  {/* Password strength (honest, simple) */}
                  {watchedPassword && (
                    <div className="rounded-[12px] border border-[#DDDBD6] bg-[#FBFAF7] px-4 py-3">
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="text-[#5D6370]">Password strength</span>
                        <span className={passwordStrength >= 80 ? 'text-[#1F6F6A]' : passwordStrength >= 50 ? 'text-[#A0621A]' : 'text-[#B85C5C]'}>
                          {passwordStrength >= 80 ? 'Strong' : passwordStrength >= 50 ? 'Fair' : 'Weak'}
                        </span>
                      </div>
                      <div className="mt-2 h-1 overflow-hidden rounded-full bg-[#DDDBD6]">
                        <div className={`h-full rounded-full transition-all ${passwordStrength >= 80 ? 'bg-[#3ECFB2]' : passwordStrength >= 50 ? 'bg-[#F07C2E]' : 'bg-[#D97070]'}`} style={{ width: `${passwordStrength}%` }} />
                      </div>
                      <p className="mt-2 text-[11px] text-[#5D6370]">Use 8+ characters with upper/lowercase, a number, and a symbol.</p>
                    </div>
                  )}

                  <div className="space-y-2">
                    <Label htmlFor="phone" className="text-[13px] font-medium text-[#2F343D]">Phone number <span className="font-normal text-[#5D6370]">(optional)</span></Label>
                    <Input id="phone" type="tel" placeholder="+254 700 000 000" {...register('phone')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                  </div>

                  {/* Terms */}
                  <div className="space-y-3 rounded-[16px] border border-[#DDDBD6] bg-[#FBFAF7] p-4">
                    <label className="flex items-start gap-3 text-[13px] leading-[1.7] text-[#3C414C]">
                      <Checkbox id="terms" checked={watch('terms_accepted') || false} onCheckedChange={(checked) => setValue('terms_accepted', checked)} className="mt-0.5" />
                      <span>
                        I agree to the{' '}
                        <a href="https://afritechbridge.online/terms" target="_blank" rel="noreferrer" className="font-medium text-[#101319] underline underline-offset-2">Terms of Service</a>
                        {' '}and{' '}
                        <a href="https://afritechbridge.online/privacy" target="_blank" rel="noreferrer" className="font-medium text-[#101319] underline underline-offset-2">Privacy Policy</a>.
                        <span className="text-[#B85C5C]"> *</span>
                      </span>
                    </label>
                    {errors.terms_accepted && <p className="text-[12px] text-[#B85C5C]">{errors.terms_accepted.message}</p>}
                    <label className="flex items-start gap-3 text-[13px] leading-[1.7] text-[#5D6370]">
                      <Checkbox id="marketing" checked={agreedToMarketing} onCheckedChange={setAgreedToMarketing} className="mt-0.5" />
                      <span>Send me occasional product updates and opportunity alerts. <span className="text-[#5D6370]">(optional)</span></span>
                    </label>
                  </div>

                  <div className="flex items-center justify-between gap-4 pt-2">
                    <p className="text-[13px] text-[#3C414C]">
                      Already have an account? <Link to="/login" state={(() => { const fromState = location.state?.from; const returnTo = extractReturnUrl(location); const payload = {}; const formattedFrom = typeof fromState === 'string' ? { pathname: fromState } : fromState; if (formattedFrom) payload.from = formattedFrom; if (returnTo) payload.returnTo = returnTo; return Object.keys(payload).length ? payload : undefined; })()} className="font-medium text-[#101319] underline decoration-[#101319]/25 underline-offset-4 hover:decoration-[#101319]">Sign in</Link>
                    </p>
                    <Button type="button" onClick={nextStep} disabled={!canProceedToStep2()} className="inline-flex h-11 items-center justify-center gap-2 rounded-[14px] bg-[#101319] px-6 text-[14px] font-medium text-white transition-colors hover:bg-[#2A2E36] disabled:cursor-not-allowed disabled:opacity-50">
                      Continue <ArrowRight className="ml-2 h-4 w-4" />
                    </Button>
                  </div>
                </div>
              )}

              {currentStep === 2 && (
                <div className="space-y-6">
                  {selectedRole === 'employer' ? (
                    <>
                      <div className="space-y-4">
                        <div className="border-b border-[#DDDBD6] pb-3">
                          <p className="text-[14px] font-medium text-[#101319]">Professional information</p>
                          <p className="mt-1 text-[12px] text-[#5D6370]">Your role at the organization.</p>
                        </div>
                        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                          <div className="space-y-2">
                            <Label htmlFor="job_title" className="text-[13px] font-medium text-[#2F343D]">Job title <span className="text-[#B85C5C]">*</span></Label>
                            <Input id="job_title" placeholder="e.g. HR Manager" {...register('job_title')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                            {errors.job_title && <p className="text-[12px] text-[#B85C5C]">{errors.job_title.message}</p>}
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="department" className="text-[13px] font-medium text-[#2F343D]">Department</Label>
                            <Input id="department" placeholder="e.g. Human Resources" {...register('department')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="work_phone" className="text-[13px] font-medium text-[#2F343D]">Work phone</Label>
                            <Input id="work_phone" type="tel" placeholder="+254 700 000 000" {...register('work_phone')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="work_email" className="text-[13px] font-medium text-[#2F343D]">Work email</Label>
                            <Input id="work_email" type="email" placeholder="name@company.com" {...register('work_email')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                            {errors.work_email && <p className="text-[12px] text-[#B85C5C]">{errors.work_email.message}</p>}
                          </div>
                        </div>
                        <label className="flex items-center gap-3 text-[13px] text-[#3C414C]">
                          <Checkbox id="hiring_authority" {...register('hiring_authority')} />
                          <span>I have hiring authority in my organization</span>
                        </label>
                      </div>

                      <div className="space-y-4 border-t border-[#DDDBD6] pt-6">
                        <div className="pb-1">
                          <p className="text-[14px] font-medium text-[#101319]">Company information</p>
                          <p className="mt-1 text-[12px] text-[#5D6370]">Helps candidates recognize your organization.</p>
                        </div>
                        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                          <div className="space-y-2">
                            <Label htmlFor="company_name" className="text-[13px] font-medium text-[#2F343D]">Company name</Label>
                            <Input id="company_name" placeholder="Company name" {...register('company_name')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          </div>
                          <div className="space-y-2">
                            <Label className="text-[13px] font-medium text-[#2F343D]">Industry</Label>
                            <Select onValueChange={(value) => { setValue('industry', value); trigger('industry'); }}>
                              <SelectTrigger className="h-11 rounded-[12px] border-[#D2D1CD] bg-white text-[14px] text-[#101319] shadow-none focus:ring-0"><SelectValue placeholder="Select industry" /></SelectTrigger>
                              <SelectContent>{industries.map((industry) => (<SelectItem key={industry} value={industry.toLowerCase().replace(/\s+/g, '_')}>{industry}</SelectItem>))}</SelectContent>
                            </Select>
                            <input type="hidden" {...register('industry')} />
                          </div>
                          <div className="space-y-2">
                            <Label className="text-[13px] font-medium text-[#2F343D]">Company size</Label>
                            <Select onValueChange={(value) => { setValue('company_size', value); trigger('company_size'); }}>
                              <SelectTrigger className="h-11 rounded-[12px] border-[#D2D1CD] bg-white text-[14px] text-[#101319] shadow-none focus:ring-0"><SelectValue placeholder="Select size" /></SelectTrigger>
                              <SelectContent>{companySizes.map((size) => (<SelectItem key={size} value={size.toLowerCase().replace(/\s+/g, '_')}>{size}</SelectItem>))}</SelectContent>
                            </Select>
                            <input type="hidden" {...register('company_size')} />
                          </div>
                          <div className="space-y-2">
                            <Label className="text-[13px] font-medium text-[#2F343D]">Company type</Label>
                            <Select onValueChange={(value) => { setValue('company_type', value); trigger('company_type'); }}>
                              <SelectTrigger className="h-11 rounded-[12px] border-[#D2D1CD] bg-white text-[14px] text-[#101319] shadow-none focus:ring-0"><SelectValue placeholder="Select type" /></SelectTrigger>
                              <SelectContent>{companyTypes.map((type) => (<SelectItem key={type} value={type.toLowerCase().replace(/\s+/g, '_')}>{type}</SelectItem>))}</SelectContent>
                            </Select>
                            <input type="hidden" {...register('company_type')} />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="company_website" className="text-[13px] font-medium text-[#2F343D]">Website</Label>
                            <Input id="company_website" type="url" placeholder="https://company.com" {...register('company_website')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                            {errors.company_website && <p className="text-[12px] text-[#B85C5C]">{errors.company_website.message}</p>}
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="founded_year" className="text-[13px] font-medium text-[#2F343D]">Founded year</Label>
                            <Input id="founded_year" type="number" min="1800" max={new Date().getFullYear()} placeholder={String(new Date().getFullYear())} {...register('founded_year', { valueAsNumber: true })} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          </div>
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="company_description" className="text-[13px] font-medium text-[#2F343D]">Company description</Label>
                          <Textarea id="company_description" placeholder="What does your company do?" rows={3} {...register('company_description')} className="rounded-[12px] border-[#D2D1CD] bg-white px-4 py-3 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                        </div>
                      </div>

                      <div className="space-y-4 border-t border-[#DDDBD6] pt-6">
                        <div className="pb-1">
                          <p className="text-[14px] font-medium text-[#101319]">Company location <span className="font-normal text-[#5D6370]">(optional)</span></p>
                        </div>
                        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                          <div className="space-y-2 sm:col-span-2">
                            <Label htmlFor="address_line1" className="text-[13px] font-medium text-[#2F343D]">Address</Label>
                            <Input id="address_line1" placeholder="Street address" {...register('address_line1')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          </div>
                          <div className="space-y-2"><Label htmlFor="city" className="text-[13px] font-medium text-[#2F343D]">City</Label><Input id="city" placeholder="City" {...register('city')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" /></div>
                          <div className="space-y-2"><Label htmlFor="state" className="text-[13px] font-medium text-[#2F343D]">State / Province</Label><Input id="state" placeholder="State or province" {...register('state')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" /></div>
                          <div className="space-y-2"><Label htmlFor="country" className="text-[13px] font-medium text-[#2F343D]">Country</Label><Input id="country" placeholder="Country" {...register('country')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" /></div>
                          <div className="space-y-2"><Label htmlFor="postal_code" className="text-[13px] font-medium text-[#2F343D]">Postal code</Label><Input id="postal_code" placeholder="Postal code" {...register('postal_code')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" /></div>
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="space-y-4">
                      <div className="border-b border-[#DDDBD6] pb-3">
                        <p className="text-[14px] font-medium text-[#101319]">Professional details <span className="font-normal text-[#5D6370]">(optional)</span></p>
                        <p className="mt-1 text-[12px] text-[#5D6370]">You can complete this later in your career profile. It helps improve matching.</p>
                      </div>
                      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                        <div className="space-y-2">
                          <Label htmlFor="desired_position" className="text-[13px] font-medium text-[#2F343D]">Desired role</Label>
                          <Input id="desired_position" placeholder="e.g. Software Developer" {...register('desired_position')} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="years_of_experience" className="text-[13px] font-medium text-[#2F343D]">Years of experience</Label>
                          <Input id="years_of_experience" type="number" min="0" max="50" {...register('years_of_experience', { valueAsNumber: true })} className="h-11 rounded-[12px] border-[#D2D1CD] bg-white px-4 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                        </div>
                        <div className="space-y-2 sm:col-span-2">
                          <Label className="text-[13px] font-medium text-[#2F343D]">Education level</Label>
                          <Select onValueChange={(value) => { setValue('education_level', value); trigger('education_level'); }}>
                            <SelectTrigger className="h-11 rounded-[12px] border-[#D2D1CD] bg-white text-[14px] text-[#101319] shadow-none focus:ring-0"><SelectValue placeholder="Select education level" /></SelectTrigger>
                            <SelectContent>{educationLevels.map((level) => (<SelectItem key={level} value={level.toLowerCase().replace(/\s+/g, '_')}>{level}</SelectItem>))}</SelectContent>
                          </Select>
                          <input type="hidden" {...register('education_level')} />
                        </div>
                        <div className="space-y-2 sm:col-span-2">
                          <Label htmlFor="skills" className="text-[13px] font-medium text-[#2F343D]">Skills</Label>
                          <Textarea id="skills" placeholder="e.g. JavaScript, React, Node.js" rows={3} {...register('skills')} className="rounded-[12px] border-[#D2D1CD] bg-white px-4 py-3 text-[14px] text-[#101319] placeholder:text-[#8A9099] shadow-none focus-visible:border-[#101319] focus-visible:ring-0" />
                          <p className="text-[11px] text-[#5D6370]">Separate skills with commas.</p>
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-4 border-t border-[#DDDBD6] pt-6">
                    <Button type="button" variant="outline" onClick={prevStep} className="inline-flex h-11 items-center justify-center gap-2 rounded-[14px] border border-[#D9D8D4] bg-white px-5 text-[14px] font-medium text-[#101319] transition-colors hover:bg-[#F6F6F4]">
                      <ArrowLeft className="mr-2 h-4 w-4" /> Back
                    </Button>
                    <Button type="submit" disabled={isLoading || !canSubmitForm()} className="inline-flex h-11 items-center justify-center gap-2 rounded-[14px] bg-[#101319] px-6 text-[14px] font-medium text-white transition-colors hover:bg-[#2A2E36] disabled:cursor-not-allowed disabled:opacity-50">
                      {isLoading ? (<><Loader2 className="mr-2 h-4 w-4 animate-spin" />Creating account...</>) : (<>Create account <ArrowRight className="ml-2 h-4 w-4" /></>)}
                    </Button>
                  </div>
                </div>
              )}
            </form>

            <p className="mt-10 text-[12px] leading-[1.7] text-[#7A7F87]">
              By creating an account you agree to our{' '}
              <a href="https://afritechbridge.online/terms" className="text-[#3C414C] underline underline-offset-2" target="_blank" rel="noreferrer">Terms</a>
              {' '}and{' '}
              <a href="https://afritechbridge.online/privacy" className="text-[#3C414C] underline underline-offset-2" target="_blank" rel="noreferrer">Privacy Policy</a>.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Register;

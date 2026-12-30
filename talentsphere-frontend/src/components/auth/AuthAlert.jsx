import { AlertCircle, CheckCircle2, Info } from 'lucide-react';

const ICONS = {
  error: AlertCircle,
  success: CheckCircle2,
  info: Info,
  warn: AlertCircle
};

/**
 * Accessible inline notification for authentication forms.
 * Errors use role="alert"; success/info use role="status" so screen
 * readers announce them without stealing focus.
 */
const AuthAlert = ({ variant = 'error', children }) => {
  const Icon = ICONS[variant] || AlertCircle;
  const role = variant === 'error' ? 'alert' : 'status';

  return (
    <div className={`authx-alert authx-alert-${variant}`} role={role}>
      <Icon className="h-4 w-4" aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
};

export default AuthAlert;
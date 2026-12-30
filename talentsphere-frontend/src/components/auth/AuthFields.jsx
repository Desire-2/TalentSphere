import { useId, useState } from 'react';
import { Eye, EyeOff, AlertCircle, Check, X } from 'lucide-react';
import { passwordRules, scorePassword, strengthMeta } from '../../utils/passwordStrength';

/**
 * Reusable, accessible form field primitives for AfriTech Bridge auth forms.
 * They are ref-forwardable so they compose with react-hook-form's register().
 */

const FieldShell = ({ id, label, required, optional, error, help, afterLabel, children }) => (
  <div className={`authx-field${afterLabel ? ' authx-field-has-aside' : ''}`}>
    {label && (
      <div className="authx-label">
        <label htmlFor={id}>
          {label}
          {required && <span className="authx-label-req" aria-hidden="true">*</span>}
          {!required && optional && <span className="authx-label-opt"> · optional</span>}
        </label>
      </div>
    )}
    {children}
    {/* Rendered after the control in DOM order so keyboard users reach the
        field before this aside link, while the grid keeps it beside the label. */}
    {afterLabel && <div className="authx-label-aside">{afterLabel}</div>}
    {error ? (
      <p className="authx-error" id={id ? `${id}-error` : undefined} role="alert">
        <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
        {error}
      </p>
    ) : help ? (
      <p className="authx-help" id={id ? `${id}-help` : undefined}>{help}</p>
    ) : null}
  </div>
);

/** Plain text / email / tel input with optional leading icon. */
export const AuthTextInput = ({
  label,
  required,
  optional,
  error,
  help,
  icon: Icon,
  className = '',
  id: idProp,
  ...inputProps
}) => {
  const autoId = useId();
  const id = idProp || autoId;

  return (
    <FieldShell id={id} label={label} required={required} optional={optional} error={error} help={help}>
      <div className="authx-control">
        {Icon && <Icon className="authx-input-leading" aria-hidden="true" />}
        <input
          id={id}
          className={`authx-input ${Icon ? 'authx-input-has-icon' : ''} ${className}`}
          aria-invalid={error ? 'true' : undefined}
          aria-describedby={error ? `${id}-error` : help ? `${id}-help` : undefined}
          {...inputProps}
        />
      </div>
    </FieldShell>
  );
};

/**
 * Password input with show/hide control and optional live strength meter.
 */
export const AuthPasswordInput = ({
  label = 'Password',
  required,
  error,
  help,
  afterLabel,
  strengthValue,
  showStrength = false,
  showRequirements = false,
  className = '',
  id: idProp,
  ...inputProps
}) => {
  const autoId = useId();
  const id = idProp || autoId;
  const [visible, setVisible] = useState(false);

  return (
    <FieldShell id={id} label={label} required={required} error={error} help={help} afterLabel={afterLabel}>
      <div className="authx-control">
        <input
          id={id}
          type={visible ? 'text' : 'password'}
          className={`authx-input authx-input-suffix ${className}`}
          aria-invalid={error ? 'true' : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          {...inputProps}
        />
        <button
          type="button"
          className="authx-input-btn"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-controls={id}
        >
          {visible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
        </button>
      </div>
      {showStrength && <PasswordStrength value={strengthValue || ''} />}
      {showRequirements && <PasswordRequirements value={strengthValue || ''} />}
    </FieldShell>
  );
};

/** Four-segment strength meter with an accessible label. */
export const PasswordStrength = ({ value }) => {
  const score = scorePassword(value);
  const meta = strengthMeta[score] || strengthMeta[0];
  const filled = Math.max(score >= 5 ? 4 : score, value ? 1 : 0);

  if (!value) return null;

  return (
    <div className="authx-strength">
      <div className="authx-strength-bars" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <span className="authx-strength-bar" key={i}>
            {i < filled && <span style={{ background: meta.color }} />}
          </span>
        ))}
      </div>
      <div className="authx-strength-row">
        <span>Password strength</span>
        <span className="authx-strength-label" style={{ color: meta.color }} aria-live="polite">
          {meta.label}
        </span>
      </div>
    </div>
  );
};

/** Live checklist of the backend password requirements. */
export const PasswordRequirements = ({ value }) => {
  if (!value) return null;

  return (
    <ul className="authx-reqs">
      {passwordRules.map((rule) => {
        const met = rule.test(value);
        return (
          <li className="authx-req" key={rule.id} data-met={met}>
            {met ? <Check aria-hidden="true" /> : <X aria-hidden="true" />}
            {rule.label}
          </li>
        );
      })}
    </ul>
  );
};

/** Native select styled to the same system. */
export const AuthSelect = ({ label, required, optional, error, help, children, id: idProp, ...selectProps }) => {
  const autoId = useId();
  const id = idProp || autoId;

  return (
    <FieldShell id={id} label={label} required={required} optional={optional} error={error} help={help}>
      <select
        id={id}
        className="authx-select"
        aria-invalid={error ? 'true' : undefined}
        {...selectProps}
      >
        {children}
      </select>
    </FieldShell>
  );
};

/** Textarea with the same field chrome. */
export const AuthTextarea = ({ label, required, optional, error, help, id: idProp, className = '', ...props }) => {
  const autoId = useId();
  const id = idProp || autoId;

  return (
    <FieldShell id={id} label={label} required={required} optional={optional} error={error} help={help}>
      <textarea
        id={id}
        className={`authx-textarea ${className}`}
        aria-invalid={error ? 'true' : undefined}
        {...props}
      />
    </FieldShell>
  );
};

/** Checkbox with label and optional error message. */
export const AuthCheckbox = ({ id: idProp, error, children, ...inputProps }) => {
  const autoId = useId();
  const id = idProp || autoId;

  return (
    <div className="authx-field" style={{ marginBottom: error ? 8 : 0 }}>
      <label className="authx-check" htmlFor={id}>
        <input id={id} type="checkbox" aria-invalid={error ? 'true' : undefined} {...inputProps} />
        <span>{children}</span>
      </label>
      {error && (
        <p className="authx-error" role="alert">
          <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
          {error}
        </p>
      )}
    </div>
  );
};

/** Section header used to group related fields inside a form. */
export const AuthSection = ({ title, note }) => (
  <div className="authx-section">
    <span className="authx-section-title">{title}</span>
    {note && <span className="authx-section-note">{note}</span>}
  </div>
);

/** Primary submit button with built-in loading state. */
export const AuthSubmitButton = ({ loading, loadingText = 'Please wait…', children, variant = 'primary', className = '', disabled, ...props }) => (
  <button
    type="submit"
    className={`authx-btn authx-btn-block authx-btn-${variant} ${className}`}
    disabled={disabled || loading}
    aria-busy={loading || undefined}
    {...props}
  >
    {loading ? (
      <>
        <span className="authx-spinner" aria-hidden="true" />
        {loadingText}
      </>
    ) : (
      children
    )}
  </button>
);
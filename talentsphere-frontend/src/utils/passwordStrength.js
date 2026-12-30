/**
 * Password rules and strength scoring shared by the auth forms.
 * The hard requirements mirror the backend validator in
 * backend/src/routes/auth.py (validate_password): 8+ characters with an
 * uppercase letter, a lowercase letter and a number.
 */

export const passwordRules = [
  { id: 'len', label: '8+ characters', test: (v) => v.length >= 8 },
  { id: 'upper', label: 'Uppercase', test: (v) => /[A-Z]/.test(v) },
  { id: 'lower', label: 'Lowercase', test: (v) => /[a-z]/.test(v) },
  { id: 'number', label: 'Number', test: (v) => /\d/.test(v) }
];

/** 0–5 heuristic score used only for the visual strength meter. */
export const scorePassword = (value) => {
  if (!value) return 0;
  let score = 0;
  if (value.length >= 8) score += 1;
  if (value.length >= 12) score += 1;
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;
  return Math.min(score, 5);
};

export const strengthMeta = [
  { label: '', color: '' },
  { label: 'Weak', color: '#D97070' },
  { label: 'Fair', color: '#F07C2E' },
  { label: 'Good', color: '#3ECFB2' },
  { label: 'Strong', color: '#1F9C86' },
  { label: 'Excellent', color: '#146B5C' }
];
/* One definition of what an opportunity's status means and which action it
   should offer next.

   Both the employer list and the admin review queue render status actions, and
   they used to guess independently — which produced buttons the API would
   reject (publishing a listing whose deadline has passed), labels that did not
   match the transition (a closed listing offering "Publish"), and a Close
   action on drafts. This module is the single source of truth for both.

   The rules mirror the backend:
   - `PUT /api/career/opportunities/:id` and the admin status endpoint accept
     draft | published | paused | closed.
   - Publishing is refused while the deadline is in the past, so the button must
     not pretend that transition is available.
   - A draft with missing category fields is refused too; the composer blocks
     the same publish, so the list blocks it with a reason instead of a 422.
*/

export const OPPORTUNITY_STATUS = {
  draft: {
    label: 'Draft',
    chip: 'bg-[#EEF2F7] text-[#3C414C]',
    hint: 'Private. Only you can see this listing.',
  },
  published: {
    label: 'Published',
    chip: 'bg-[#E3F7F1] text-[#146B5C]',
    hint: 'Live in the public directory and accepting applications.',
  },
  paused: {
    label: 'Paused',
    chip: 'bg-[#FDF6EC] text-[#8A4E12]',
    hint: 'Hidden from candidates but kept for later.',
  },
  closed: {
    label: 'Closed',
    chip: 'bg-[#FDECEA] text-[#8E2A20]',
    hint: 'Applications have ended.',
  },
  expired: {
    label: 'Expired',
    chip: 'bg-[#FDECEA] text-[#8E2A20]',
    hint: 'The deadline has passed.',
  },
};

export function statusMeta(status) {
  return OPPORTUNITY_STATUS[status] || OPPORTUNITY_STATUS.draft;
}

export function statusLabel(status) {
  return statusMeta(status).label;
}

function getPath(obj, path) {
  return String(path).split('.').reduce((acc, key) => (acc == null ? acc : acc[key]), obj);
}

const isBlank = (value) => value == null || value === ''
  || (Array.isArray(value) && value.length === 0);

/* Compare on the calendar date, exactly like the backend, so the UI does not
   call something expired a few hours before the server does. */
export function isPastDeadline(item, now = new Date()) {
  const value = item?.deadline || item?.application_deadline;
  if (!value) return false;
  const text = String(value);
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return false;
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  return `${match[1]}-${match[2]}-${match[3]}` < today;
}

/* A field can live on the parent record or inside `details`; metadata may state
   the path explicitly (the deadline does). */
function fieldValue(item, field, metadata) {
  const path = metadata?.[field]?.path;
  if (path) return getPath(item, path);
  const topLevel = getPath(item, field);
  if (!isBlank(topLevel)) return topLevel;
  return getPath(item, `details.${field}`);
}

/* Required category fields still empty on this record. Used to explain — and
   pre-empt — a rejected publish. Fails open: without the field catalog nothing
   is reported, because the server still validates. */
export function missingRequiredFields(item, types, fieldMetadata = {}) {
  const schema = (types || []).find((type) => type.value === item?.opportunity_type);
  if (!schema?.fields?.length) return [];
  return schema.fields.filter((field) => isBlank(fieldValue(item, field, fieldMetadata)));
}

/* The action plan for one record: a single primary button that follows the
   status, plus the secondary moves that are actually legal right now.

   Each action carries `status` (a status change), `intent` ('edit' / 'view'),
   a `confirm` prompt, and optionally a `blocked` reason when the API would
   refuse it. Surfaces own the URLs, because employer and admin edit routes
   differ. */
export function statusActionPlan(item, { missingFields = [] } = {}) {
  const status = item?.status || 'draft';
  const pastDeadline = isPastDeadline(item) || status === 'expired';
  const close = {
    key: 'closed',
    status: 'closed',
    label: 'Close',
    tone: 'danger',
    confirm: 'Close this opportunity? This ends applications.',
  };
  // Same transition, but the word has to match what the record already is:
  // a draft is published for the first time, a paused one is resumed, a closed
  // one is reopened.
  const publishLabel = status === 'paused' ? 'Resume' : status === 'closed' ? 'Reopen' : 'Publish';
  const resume = {
    key: 'published',
    status: 'published',
    label: publishLabel,
    tone: 'primary',
    confirm: status === 'draft'
      ? 'Publish this opportunity? It will become visible to candidates.'
      : 'Publish this opportunity again? It will become visible to candidates.',
  };

  // The deadline gates publishing on the server, so offer the way forward
  // instead of a button that would fail.
  if (pastDeadline) {
    return {
      status,
      pastDeadline: true,
      primary: {
        key: 'renew',
        intent: 'edit',
        label: status === 'published' ? 'Renew deadline' : 'Set a new deadline',
        tone: 'primary',
        blocked: 'The deadline has passed, so this cannot be published until the deadline is updated.',
      },
      secondary: status === 'published' || status === 'paused' ? [close] : [],
    };
  }

  if (status === 'published') {
    return {
      status,
      pastDeadline: false,
      primary: {
        key: 'paused',
        status: 'paused',
        label: 'Pause',
        tone: 'outline',
        confirm: 'Pause this opportunity? Candidates will no longer see it as open.',
      },
      secondary: [close],
    };
  }

  if (status === 'paused') {
    return { status, pastDeadline: false, primary: resume, secondary: [close] };
  }

  if (status === 'closed') {
    return { status, pastDeadline: false, primary: resume, secondary: [] };
  }

  // Draft (and anything unrecognised): publishing is the next step, but only if
  // the record is actually complete.
  if (missingFields.length) {
    return {
      status,
      pastDeadline: false,
      primary: {
        key: 'complete',
        intent: 'edit',
        label: 'Complete details',
        tone: 'primary',
        blocked: `Required before publishing: ${missingFields.join(', ')}.`,
      },
      secondary: [],
    };
  }

  return { status, pastDeadline: false, primary: resume, secondary: [] };
}

/* Employer and admin edit routes differ, and scholarship ids are a separate
   sequence from job ids, so the kind has to travel with the id. */
export function opportunityEditUrl(item, id, { role = 'employer' } = {}) {
  const base = role === 'admin'
    ? `/admin/opportunities/edit?id=${id}&kind=${item?.kind === 'scholarship' ? 'scholarship' : 'job'}`
    : `/employer/opportunities/edit/${id}${item?.kind === 'scholarship' ? '?kind=scholarship' : ''}`;
  return base;
}
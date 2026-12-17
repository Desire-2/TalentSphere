import { useEffect, useState } from 'react';
import {
  Check, Copy, Facebook, Linkedin, Mail, MessageCircle, Share2, Twitter, X,
} from 'lucide-react';
import { toast } from 'sonner';

function opportunityUrl(item) {
  const path = item.url || `/discover/${item.kind}/${item.ref_id}`;
  return `${window.location.origin}${path}`;
}

function shareMessage(item) {
  const organisation = item.organization?.name;
  return `${item.title}${organisation ? ` at ${organisation}` : ''} — AfriTech Bridge`;
}

async function copyText(value) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const field = document.createElement('textarea');
  field.value = value;
  field.setAttribute('readonly', '');
  field.style.position = 'fixed';
  field.style.opacity = '0';
  document.body.appendChild(field);
  field.select();
  document.execCommand('copy');
  document.body.removeChild(field);
}

export function ShareOpportunity({ item, compact = false }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const url = opportunityUrl(item);
  const message = shareMessage(item);
  const encodedUrl = encodeURIComponent(url);
  const encodedText = encodeURIComponent(`${message} ${url}`);
  const supportsNativeShare = typeof navigator !== 'undefined' && Boolean(navigator.share);

  useEffect(() => {
    if (!open) return undefined;
    const handler = (event) => { if (event.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open]);

  const openDialog = (event) => {
    event.preventDefault();
    event.stopPropagation();
    setCopied(false);
    setOpen(true);
  };

  const copy = async () => {
    try {
      await copyText(url);
      setCopied(true);
      toast.success('Link copied.');
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error('Could not copy the link. Select it and copy manually.');
    }
  };

  const nativeShare = async () => {
    try {
      await navigator.share({ title: item.title, text: message, url });
      setOpen(false);
    } catch {
      // The device share sheet was dismissed; nothing to report.
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={openDialog}
        className={`career-btn career-btn-outline career-btn-sm ${compact ? '!px-2.5' : ''}`}
        aria-label={`Share ${item.title || 'this opportunity'}`}
        title="Share this opportunity"
      >
        <Share2 size={15} />
        {!compact && 'Share'}
      </button>

      {open && (
        <div
          className="fixed inset-0 z-[95] flex items-end justify-center bg-[#0B1C3A]/45 p-0 sm:items-center sm:p-6"
          role="dialog"
          aria-modal="true"
          aria-label={`Share ${item.title || 'this opportunity'}`}
        >
          <button type="button" aria-label="Close share dialog" className="absolute inset-0 cursor-default" onClick={() => setOpen(false)} />
          <div className="relative max-h-[92vh] w-full overflow-auto rounded-t-2xl bg-[#F7F5F2] p-6 shadow-xl sm:max-w-lg sm:rounded-2xl">
            <div className="mb-4 flex items-start justify-between gap-4">
              <div>
                <p className="career-section-title">Share</p>
                <h2 className="career-display mt-1 text-2xl text-[#0B1C3A]">{item.title}</h2>
              </div>
              <button type="button" onClick={() => setOpen(false)} className="career-btn career-btn-ghost career-btn-sm" aria-label="Close">
                <X size={18} />
              </button>
            </div>

            <p className="text-sm leading-relaxed text-[#5D6B7E]">
              The link opens the public Discover page. Sharing does not submit an application
              or imply that the organisation has endorsed you.
            </p>

            <label className="career-label mt-5 block" htmlFor="share-url">Opportunity link</label>
            <div className="mt-1.5 flex gap-2">
              <input
                id="share-url"
                className="career-input min-w-0 flex-1 text-xs"
                value={url}
                readOnly
                onFocus={(event) => event.target.select()}
              />
              <button type="button" className="career-btn career-btn-primary career-btn-sm shrink-0" onClick={copy}>
                {copied ? <Check size={15} /> : <Copy size={15} />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            </div>

            <div className="mt-5 grid gap-2 sm:grid-cols-2">
              <a
                href={`https://wa.me/?text=${encodedText}`}
                target="_blank"
                rel="noreferrer noopener"
                className="career-btn career-btn-outline justify-start"
              >
                <MessageCircle size={16} />WhatsApp
              </a>
              <a
                href={`mailto:?subject=${encodeURIComponent(item.title || 'Opportunity')}&body=${encodedText}`}
                className="career-btn career-btn-outline justify-start"
              >
                <Mail size={16} />Email
              </a>
              <a
                href={`https://www.linkedin.com/sharing/share-offsite/?url=${encodedUrl}`}
                target="_blank"
                rel="noreferrer noopener"
                className="career-btn career-btn-outline justify-start"
              >
                <Linkedin size={16} />LinkedIn
              </a>
              <a
                href={`https://twitter.com/intent/tweet?text=${encodeURIComponent(message)}&url=${encodedUrl}`}
                target="_blank"
                rel="noreferrer noopener"
                className="career-btn career-btn-outline justify-start"
              >
                <Twitter size={16} />X / Twitter
              </a>
              <a
                href={`https://www.facebook.com/sharer/sharer.php?u=${encodedUrl}`}
                target="_blank"
                rel="noreferrer noopener"
                className="career-btn career-btn-outline justify-start"
              >
                <Facebook size={16} />Facebook
              </a>
              {supportsNativeShare && (
                <button type="button" className="career-btn career-btn-teal justify-start" onClick={nativeShare}>
                  <Share2 size={16} />Device share
                </button>
              )}
            </div>

            <p className="career-help mt-4">
              Only share what you are comfortable making public. The listing may close or change
              after you share it.
            </p>
          </div>
        </div>
      )}
    </>
  );
}

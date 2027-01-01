import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ArrowUpRight, Bookmark, Check, FileText, Lightbulb, ListChecks, Mail, MessageSquareText,
  Plus, ScanSearch, Send, ShieldCheck, Sparkles, Wand2, X,
} from 'lucide-react';
import { toast } from 'sonner';
import {
  APPLICATION_STATUS_LABELS, careerApi, formatDate,
} from '../../services/career';
import {
  EligibilityBadge, EmptyState, MatchScore, OpportunityCard, Spinner,
} from '../../components/career/ui';

const QUICK_PROMPTS = [
  'Find opportunities that fit me',
  'What are my skill gaps?',
  'Show my application status',
  'Explain how matching works',
  'Match my CV to this job',
  'Optimize my CV for a role',
  'Draft a cover letter',
];

// Labels for the missing-context chips the Resume Intelligence agent returns.
const RIE_MISSING_LABELS = {
  resume_document_id: 'Choose a CV',
  resume: 'Choose a CV',
  job_snapshot_id: 'Add a job description',
  job: 'Add a job description',
  job_confirmation: 'Confirm the extracted job text',
  cover_letter_inputs: 'Provide the role and company',
  match_report: 'Run a match first',
  optimization_session: 'Open an optimization session',
};

function ActionCard({ action, onDecision, busy }) {
  if (!action) return null;
  const labels = {
    create_document: 'Create a document draft',
    update_preferences: 'Update matching preferences',
    save_opportunity: 'Save to your shortlist',
    update_profile_core: 'Update Career Profile (title, summary, or skills)',
  };
  const resolved = action.status !== 'proposed';
  return (
    <div className="career-card border-[#B9E8DC] bg-[#E3F7F1] p-5">
      <p className="career-section-title">Proposed action</p>
      <h3 className="career-display mt-2 text-lg text-[#0B1C3A]">{labels[action.action_type] || action.action_type}</h3>
      <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-white/70 p-3 text-xs text-[#33404F]">{JSON.stringify(action.payload, null, 2)}</pre>
      {resolved ? (
        <p className="mt-3 flex items-center gap-2 text-sm font-semibold text-[#12735F]">
          <Check size={16} />{action.status === 'confirmed' ? 'Completed' : action.status}
          {action.result?.document_id && <Link className="underline" to={`/career/documents/${action.result.document_id}`}>Open the draft</Link>}
        </p>
      ) : (
        <div className="mt-4 flex gap-2">
          <button type="button" className="career-btn career-btn-primary career-btn-sm" disabled={busy} onClick={() => onDecision(action.id, 'confirm')}>
            <Check size={14} />Confirm
          </button>
          <button type="button" className="career-btn career-btn-outline career-btn-sm" disabled={busy} onClick={() => onDecision(action.id, 'dismiss')}>
            <X size={14} />Not now
          </button>
        </div>
      )}
      <p className="career-help mt-3">The agent cannot make this change without your confirmation.</p>
    </div>
  );
}

function RiLink({ to, children, primary = false }) {
  if (!to) return null;
  return (
    <Link to={to} className={`career-btn career-btn-sm ${primary ? 'career-btn-primary' : 'career-btn-outline'}`}>
      {children}
    </Link>
  );
}

function RiWorkspacePanel({ workspace }) {
  const type = workspace.type;
  const data = workspace.data || {};
  const meta = workspace.meta || {};
  const links = data.links || {};

  if (type === 'resume_context_required') {
    const missing = data.missing || [];
    return (
      <div className="space-y-5">
        <div className="career-card p-5">
          <h3 className="career-display text-lg text-[#0B1C3A]">I need a little more to help with that</h3>
          {data.message && <p className="mt-2 text-sm leading-relaxed text-[#5D6B7E]">{data.message}</p>}
          {missing.length > 0 && (
            <ul className="mt-4 space-y-2">
              {missing.map((item) => (
                <li key={item} className="flex items-center gap-2 text-sm font-semibold text-[#33404F]">
                  <X size={15} className="text-[#F07C2E]" />{RIE_MISSING_LABELS[item] || String(item).replace(/_/g, ' ')}
                </li>
              ))}
            </ul>
          )}
          {data.job_title && (
            <p className="mt-3 text-sm text-[#5D6B7E]">Job: <strong className="text-[#0B1C3A]">{data.job_title}</strong>{data.job_snapshot_id ? ' (needs confirmation)' : ''}</p>
          )}
          <div className="mt-5 flex flex-wrap gap-2">
            <RiLink to={links.builder || '/career/resume-intelligence/cv/new'}>Upload or build a CV</RiLink>
            <RiLink to={links.home || '/career/resume-intelligence'} primary>Add a job description</RiLink>
          </div>
        </div>
        <p className="text-xs leading-relaxed text-[#5D6B7E]">
          Scores and drafts are grounded only in your verified TalentSphere facts. Nothing is invented.
        </p>
      </div>
    );
  }

  if (type === 'resume_match') {
    const report = data.report || {};
    const summary = report.summary || {};
    const score = Math.round(meta.overall_score ?? report.overall_score ?? summary.overall ?? 0);
    const recommendations = data.recommendations || report.recommendations || [];
    return (
      <div className="space-y-5">
        <div className="career-card bg-[#0B1C3A] p-6 text-white">
          <p className="career-section-title !text-[#8FA3BE]">Match report</p>
          <div className="mt-3 flex items-center gap-4">
            <div className="flex h-20 w-20 shrink-0 flex-col items-center justify-center rounded-full border-4 border-[#3ECFB2]">
              <strong className="text-2xl">{score}</strong>
              <span className="text-[10px] uppercase tracking-wide text-[#8FA3BE]">score</span>
            </div>
            <div>
              <h3 className="career-display text-xl">{meta.job_title || report.job_title || 'Target role'}</h3>
              <p className="mt-1 text-sm text-[#B9C7DA]">
                {meta.company_name || report.job_company || 'Company not specified'} · CV: {report.document_title || 'your resume'}
              </p>
              {summary.band_label && <p className="mt-2 text-sm font-semibold text-[#3ECFB2]">{summary.band_label}</p>}
            </div>
          </div>
          <div className="mt-5 flex flex-wrap gap-2">
            <RiLink to={links.report || `/career/resume-intelligence/match/${report.id || meta.match_report_id || ''}`} primary>
              <ScanSearch size={14} />Open full report
            </RiLink>
            {links.optimize && <RiLink to={links.optimize}><Wand2 size={14} />Optimize the CV</RiLink>}
          </div>
        </div>
        {recommendations.length > 0 && (
          <div className="career-card bg-[#E3F7F1] p-5">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-[#0B1C3A]"><Lightbulb size={16} />Top suggestions</h3>
            <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-[#33404F]">
              {recommendations.slice(0, 5).map((rec) => <li key={rec.id || rec.what}>{rec.what || rec.improve || rec}</li>)}
            </ul>
          </div>
        )}
        <p className="text-xs leading-relaxed text-[#5D6B7E]">
          This is an independent TalentSphere estimate from the resume and job description you provided — not an employer ATS score.
        </p>
      </div>
    );
  }

  if (type === 'resume_optimization') {
    const session = data.session || {};
    const before = Math.round(meta.current_score ?? session.before_score ?? 0);
    const after = Math.round(meta.overall_score ?? session.after_score ?? before);
    const suggestions = data.suggestions || session.proposals || [];
    return (
      <div className="space-y-5">
        <div className="career-card p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="career-section-title">Optimization session</p>
              <h3 className="career-display mt-1 text-lg text-[#0B1C3A]">{meta.job_title || session.job_title || 'Target role'}</h3>
            </div>
            <span className="career-chip career-chip-navy">{session.status || 'ACTIVE'}</span>
          </div>
          <div className="mt-4 flex items-center gap-3 text-sm">
            <span className="career-chip career-chip-outline">{before} / 100 before</span>
            <ArrowUpRight size={16} className="text-[#5D6B7E]" />
            <span className="career-chip career-chip-teal">{after} / 100 after accepted changes</span>
          </div>
          <p className="mt-3 text-sm leading-relaxed text-[#5D6B7E]">
            {suggestions.length} reviewable suggestion(s). Your original CV is never changed until you accept suggestions and commit.
          </p>
          <div className="mt-4">
            <RiLink to={links.optimize || `/career/resume-intelligence/optimize/${session.id || meta.session_id || ''}`} primary>
              <Wand2 size={14} />Review suggestions
            </RiLink>
          </div>
        </div>
      </div>
    );
  }

  if (type === 'cover_letter') {
    const document = data.document || {};
    const paragraphs = document.content?.body?.paragraphs || [];
    const placeholders = data.placeholders || [];
    return (
      <div className="space-y-5">
        <div className="career-card p-5">
          <p className="career-section-title">Cover letter draft</p>
          <h3 className="career-display mt-1 text-lg text-[#0B1C3A]">{document.title || 'Cover letter'}</h3>
          {paragraphs.length > 0 && (
            <p className="mt-3 line-clamp-4 text-sm leading-relaxed text-[#5D6B7E]">
              {paragraphs.map((p) => p.text).join(' ')}
            </p>
          )}
          {placeholders.length > 0 && (
            <div className="mt-3 rounded-lg bg-[#FFF1E8] p-3 text-xs leading-relaxed text-[#C45A11]">
              <strong>Placeholders to complete:</strong> {placeholders.join(', ')}
            </div>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <RiLink to={links.cover_letter || `/career/resume-intelligence/cover-letter/${document.id || meta.cover_letter_id || ''}`} primary>
              <Mail size={14} />Open and edit
            </RiLink>
          </div>
        </div>
        <p className="text-xs leading-relaxed text-[#5D6B7E]">
          Grounded in your verified facts. Review every paragraph before sending — the agent never invents experience.
        </p>
      </div>
    );
  }

  if (type === 'resume_match_unavailable' || type === 'resume_entitlement_required') {
    const usage = data.usage || {};
    return (
      <div className="space-y-5">
        <div className="career-card bg-[#FFF1E8] p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-[#C45A11]"><Sparkles size={16} />Monthly allowance reached</h3>
          <p className="mt-2 text-sm leading-relaxed text-[#33404F]">{data.message || 'You have reached the free monthly limit.'}</p>
          {Object.keys(usage).length > 0 && (
            <pre className="mt-3 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-white/70 p-3 text-xs text-[#33404F]">{JSON.stringify(usage, null, 2)}</pre>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <RiLink to="/career/career-agent/plan" primary>See plans</RiLink>
            <RiLink to={links.home || '/career/resume-intelligence'}>Back to Resume Intelligence</RiLink>
          </div>
        </div>
        <p className="text-xs leading-relaxed text-[#5D6B7E]">
          Deterministic tools — manual edits, version history, exports and ATS structure checks — stay free and unlimited.
        </p>
      </div>
    );
  }

  return null;
}

function WorkspacePanel({ workspace, action, onDecision, busy, capabilities }) {
  if (!workspace) {
    return (
      <div className="space-y-5">
        <div className="career-card bg-[#0B1C3A] p-6 text-white">
          <p className="career-section-title !text-[#8FA3BE]">Your career workspace</p>
          <h2 className="career-display mt-2 text-2xl">Ask for something concrete.</h2>
          <p className="mt-3 text-sm leading-relaxed text-[#B9C7DA]">
            This panel fills with your actual matches, application records, skill gaps or document drafts —
            whatever your conversation needs.
          </p>
        </div>
        <div className="career-card p-5">
          <h3 className="career-display text-lg text-[#0B1C3A]">What the agent can do</h3>
          <ul className="mt-3 space-y-2.5">
            {(capabilities?.capabilities || [
              'Rank open opportunities with explainable matching.',
              'Draft a tailored CV or cover letter from profile facts.',
              'Track the real status of your applications.',
            ]).map((item) => (
              <li key={item} className="flex gap-2 text-sm leading-relaxed text-[#33404F]">
                <Check size={16} className="mt-0.5 shrink-0 text-[#1F9C86]" />{item}
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs leading-relaxed text-[#5D6B7E]">To import a CV, use <Link className="font-semibold text-[#1F9C86] underline" to="/career/profile">Career profile</Link> and review every extracted item before applying.</p>
        </div>
        <div className="career-card p-5">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-[#0B1C3A]"><ShieldCheck size={16} />Boundaries</h3>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-xs leading-relaxed text-[#5D6B7E]">
            {(capabilities?.limitations || [
              'The agent never submits an application for you.',
              'No score guarantees selection, an interview or funding.',
            ]).map((item) => <li key={item}>{item}</li>)}
            <li>Your profile is never changed silently: review and approve any proposed changes.</li>
          </ul>
        </div>
      </div>
    );
  }

  const RIE_TYPES = [
    'resume_context_required', 'resume_match', 'resume_optimization',
    'cover_letter', 'resume_match_unavailable', 'resume_entitlement_required',
  ];
  if (RIE_TYPES.includes(workspace.type)) {
    return (
      <div className="space-y-5">
        <div>
          <p className="career-section-title">Resume Intelligence</p>
          <h2 className="career-display mt-1 text-2xl text-[#0B1C3A]">{workspace.title || 'Your document workspace'}</h2>
        </div>
        <RiWorkspacePanel workspace={workspace} />
        <div className="flex flex-wrap gap-3 text-xs text-[#5D6B7E]">
          <Link to="/career/resume-intelligence" className="inline-flex items-center gap-1.5 font-semibold text-[#1F9C86]">
            <Sparkles size={13} />Open Resume Intelligence workspace
          </Link>
          <Link to="/career/documents" className="inline-flex items-center gap-1.5 font-semibold text-[#1F9C86]">
            <FileText size={13} />Document library
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <p className="career-section-title">Context workspace</p>
          <h2 className="career-display mt-1 text-2xl text-[#0B1C3A]">{workspace.title}</h2>
        </div>
        {workspace.meta?.criteria_version && <span className="career-chip career-chip-outline">Rules {workspace.meta.criteria_version}</span>}
      </div>

      {workspace.type === 'matches' && (
        workspace.data?.length ? (
          <div className="grid gap-4 xl:grid-cols-2">
            {workspace.data.map((item) => <OpportunityCard key={item.id} item={item} />)}
          </div>
        ) : (
          <EmptyState title="No eligible matches yet" description="Complete your career preferences and profile, then ask the agent to search again." action={<Link to="/career/onboarding" className="career-btn career-btn-primary">Update preferences</Link>} />
        )
      )}

      {workspace.type === 'match_detail' && workspace.data && (
        <div className="space-y-5">
          <div className="career-card p-5">
            <div className="flex items-center gap-4">
              <MatchScore match={workspace.data} />
              <div>
                <EligibilityBadge status={workspace.data.eligibility_status} />
                <p className="mt-2 text-sm leading-relaxed text-[#33404F]">{workspace.data.explanation}</p>
              </div>
            </div>
            <Link to={workspace.data.opportunity.url} className="career-btn career-btn-outline career-btn-sm mt-4">
              Open opportunity<ArrowUpRight size={14} />
            </Link>
          </div>
          <div className="career-card p-5">
            <h3 className="career-display text-lg text-[#0B1C3A]">Score breakdown</h3>
            <div className="mt-4 space-y-4">
              {(workspace.data.breakdown?.criteria || []).map((criterion) => (
                <div key={criterion.key}>
                  <div className="flex justify-between text-sm">
                    <span className="font-semibold text-[#0B1C3A]">{criterion.label}</span>
                    <span className="text-[#5D6B7E]">{criterion.points}/{criterion.weight}</span>
                  </div>
                  <div className="mt-1.5 h-1.5 rounded-full bg-[#E8E6E1]">
                    <div className="h-full rounded-full bg-[#3ECFB2]" style={{ width: `${criterion.ratio * 100}%` }} />
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#5D6B7E]">{criterion.evidence}</p>
                </div>
              ))}
            </div>
          </div>
          {workspace.data.improvement_actions?.length > 0 && (
            <div className="career-card bg-[#E3F7F1] p-5">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-[#0B1C3A]"><Lightbulb size={16} />Suggested improvements</h3>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-[#33404F]">
                {workspace.data.improvement_actions.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}

      {workspace.type === 'applications' && (
        <div className="career-card divide-y divide-[#E3E1DC]">
          {workspace.data?.length ? workspace.data.map((application) => (
            <Link key={`${application.kind}-${application.id}`} to={`/career/applications/${application.kind}/${application.id}`} className="flex items-center justify-between gap-3 p-4 no-underline hover:bg-[#F1EFEB]">
              <div>
                <p className="text-sm font-semibold text-[#0B1C3A]">{application.title}</p>
                <p className="mt-0.5 text-xs text-[#5D6B7E]">Updated {formatDate(application.updated_at)}</p>
              </div>
              <span className="career-chip career-chip-navy">{APPLICATION_STATUS_LABELS[application.status] || application.status}</span>
            </Link>
          )) : <p className="p-5 text-sm text-[#5D6B7E]">No applications tracked yet.</p>}
        </div>
      )}

      {workspace.type === 'skill_gaps' && (
        <div className="career-card p-5">
          {workspace.data?.length ? (
            <ul className="space-y-3">
              {workspace.data.map((gap) => (
                <li key={gap.skill} className="flex items-center justify-between gap-3 border-b border-[#E3E1DC] pb-3 text-sm last:border-0">
                  <span className="font-semibold capitalize text-[#0B1C3A]">{gap.skill}</span>
                  <span className="career-chip career-chip-orange">In {gap.appears_in} matches</span>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-[#5D6B7E]">No repeated gaps found in your strongest matches.</p>}
          <Link to="/career/development" className="career-btn career-btn-outline career-btn-sm mt-5">Open career development</Link>
        </div>
      )}

      {['document_proposal', 'preference_proposal', 'save_proposal'].includes(workspace.type) && (
        <div className="career-card p-5">
          <p className="text-sm leading-relaxed text-[#33404F]">
            {workspace.type === 'document_proposal' && 'The agent will generate a draft from facts already in your profile. You review and approve it separately.'}
            {workspace.type === 'preference_proposal' && 'Review the proposed preference changes before they affect your matching.'}
            {workspace.type === 'save_proposal' && 'Add this opportunity to your shortlist so you can return to it.'}
          </p>
          <ActionCard action={action} onDecision={onDecision} busy={busy} />
        </div>
      )}

      {workspace.type === 'preferences' && (
        <div className="career-card p-5">
          <pre className="whitespace-pre-wrap text-xs leading-relaxed text-[#33404F]">{JSON.stringify(workspace.data, null, 2)}</pre>
          <Link to="/career/onboarding" className="career-btn career-btn-outline career-btn-sm mt-4">Edit preferences</Link>
        </div>
      )}
    </div>
  );
}

export default function AgentWorkspace() {
  const location = useLocation();
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [workspace, setWorkspace] = useState(null);
  const [action, setAction] = useState(null);
  const [capabilities, setCapabilities] = useState(null);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState(null);
  const scrollRef = useRef(null);
  const initialisedRef = useRef(false);

  const scrollToBottom = () => {
    requestAnimationFrame(() => {
      if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    });
  };

  const openConversation = useCallback(async (id) => {
    setActiveId(id);
    setWorkspace(null);
    setAction(null);
    try {
      const result = await careerApi.getConversation(id);
      setMessages(result.conversation.messages || []);
      const lastAssistant = [...(result.conversation.messages || [])].reverse().find((message) => message.role === 'assistant');
      if (lastAssistant?.payload?.workspace) setWorkspace(lastAssistant.payload.workspace);
      if (lastAssistant?.payload?.action) setAction(lastAssistant.payload.action);
      scrollToBottom();
    } catch (err) {
      toast.error(err.message);
    }
  }, []);

  const newConversation = useCallback(async (initialMessage, context) => {
    const result = await careerApi.createConversation({ context: context || {} });
    setConversations((current) => [result.conversation, ...current]);
    setActiveId(result.conversation.id);
    setMessages([]);
    setWorkspace(null);
    setAction(null);
    if (initialMessage) {
      await sendMessage(result.conversation.id, initialMessage, context);
    }
    return result.conversation.id;
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const sendMessage = useCallback(async (conversationId, text, context) => {
    if (!text?.trim()) return;
    setSending(true);
    setError(null);
    setInput('');
    const optimistic = {
      id: `local-${Date.now()}`,
      role: 'user',
      content: text,
      created_at: new Date().toISOString(),
    };
    setMessages((current) => [...current, optimistic]);
    scrollToBottom();
    try {
      const result = await careerApi.sendAgentMessage(conversationId, text, context);
      setMessages((current) => [
        ...current.filter((message) => message.id !== optimistic.id),
        result.user_message,
        result.message,
      ]);
      setWorkspace(result.workspace);
      setAction(result.action);
      setConversations((current) => current.map((conversation) => (
        conversation.id === conversationId ? { ...conversation, title: result.conversation_title || conversation.title } : conversation
      )));
      scrollToBottom();
    } catch (err) {
      setError(err);
      setMessages((current) => current.filter((message) => message.id !== optimistic.id));
      setInput(text);
    } finally {
      setSending(false);
    }
  }, []);

  useEffect(() => {
    if (initialisedRef.current) return;
    initialisedRef.current = true;
    const initialise = async () => {
      setLoading(true);
      try {
        const [list, capabilityData] = await Promise.all([
          careerApi.getConversations(),
          careerApi.getAgentCapabilities(),
        ]);
        setConversations(list.items);
        setCapabilities(capabilityData);
        const { opportunity, prompt } = location.state || {};
        if (opportunity || prompt) {
          await newConversation(prompt || 'What should I do next?', opportunity ? { last_opportunity: opportunity } : undefined);
        } else if (list.items.length) {
          await openConversation(list.items[0].id);
        } else {
          await newConversation();
        }
      } catch (err) {
        setError(err);
      } finally {
        setLoading(false);
      }
    };
    initialise();
  }, [location.state, newConversation, openConversation]);

  const submit = (event) => {
    event.preventDefault();
    if (!activeId || sending) return;
    sendMessage(activeId, input);
  };

  const decide = async (actionId, decision) => {
    setActionBusy(true);
    try {
      const result = await careerApi.decideAgentAction(actionId, decision);
      setAction(result.action);
      if (decision === 'confirm') {
        toast.success('Action completed. Nothing was submitted to an employer.');
        if (result.action.result?.document_id) {
          toast.success('Your draft is ready in the document studio.');
        }
      } else {
        toast.info('Proposal dismissed.');
      }
    } catch (err) {
      toast.error(err.message);
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1240px]">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="career-section-title mb-1">AI career agent</p>
          <h1 className="career-display text-[30px] leading-tight text-[#0B1C3A]">A conversation that does real work.</h1>
        </div>
        <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={() => newConversation()}>
          <Plus size={15} />New conversation
        </button>
      </div>

      <div className="mb-4 flex items-center gap-2 overflow-x-auto pb-1">
        <MessageSquareText size={16} className="shrink-0 text-[#5D6B7E]" />
        {conversations.slice(0, 6).map((conversation) => (
          <button
            key={conversation.id}
            type="button"
            onClick={() => openConversation(conversation.id)}
            className={`career-chip shrink-0 !px-3 !py-2 ${conversation.id === activeId ? 'career-chip-navy' : 'career-chip-outline'}`}
          >
            {conversation.title || 'Conversation'}
          </button>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section className="career-card flex h-[640px] flex-col overflow-hidden" aria-label="Conversation">
          <div className="border-b border-[#E3E1DC] px-5 py-4">
            <h2 className="career-display text-lg text-[#0B1C3A]">Conversation</h2>
            <p className="mt-0.5 text-xs text-[#5D6B7E]">Grounded in your profile, matches and application records.</p>
          </div>
          <div ref={scrollRef} className="career-chat-scroll flex-1 space-y-4 overflow-y-auto px-5 py-5">
            {loading && <Spinner label="Opening your agent…" />}
            {!loading && messages.length === 0 && (
              <div className="rounded-xl bg-[#E3F7F1] p-4 text-sm leading-relaxed text-[#33404F]">
                <p className="font-semibold text-[#0B1C3A]">Start with one of these:</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {QUICK_PROMPTS.map((prompt) => (
                    <button key={prompt} type="button" className="career-chip career-chip-outline bg-white" onClick={() => activeId && sendMessage(activeId, prompt)}>
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((message) => (
              <div key={message.id} className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[92%] px-4 py-3 text-sm leading-relaxed ${message.role === 'user' ? 'career-bubble-user' : 'career-bubble-agent'}`}>
                  <p className="whitespace-pre-wrap">{message.content}</p>
                  {message.model && <p className="mt-2 text-[10px] uppercase tracking-wide text-[#8FA3BE]">{message.model}</p>}
                </div>
              </div>
            ))}
            {sending && (
              <div className="flex justify-start">
                <div className="career-bubble-agent px-4 py-3"><Spinner label="Checking your data…" /></div>
              </div>
            )}
          </div>
          {error && <p className="mx-5 mb-2 rounded-lg bg-[#FDECEA] px-3 py-2 text-xs text-[#B42318]">{error.message}</p>}
          <form onSubmit={submit} className="border-t border-[#E3E1DC] p-4">
            <div className="flex items-end gap-2">
              <textarea
                className="career-textarea !min-h-[52px] flex-1 !py-3"
                placeholder="Ask about a match, a document, your applications…"
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault();
                    submit(event);
                  }
                }}
                aria-label="Message the career agent"
              />
              <button type="submit" className="career-btn career-btn-primary !px-4 !py-3" disabled={sending || !input.trim() || !activeId} aria-label="Send message">
                <Send size={17} />
              </button>
            </div>
            <p className="career-help mt-2">Enter to send · Shift+Enter for a new line. Actions always need confirmation.</p>
          </form>
        </section>

        <section className="min-h-[400px]" aria-label="Context workspace">
          {loading ? <div className="career-card flex justify-center p-16"><Spinner label="Loading workspace…" /></div> : (
            <WorkspacePanel workspace={workspace} action={action} onDecision={decide} busy={actionBusy} capabilities={capabilities} />
          )}
        </section>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-4 text-xs text-[#5D6B7E]">
        <span className="inline-flex items-center gap-1.5"><ShieldCheck size={14} />Listing text is treated as untrusted data.</span>
        <span className="inline-flex items-center gap-1.5"><ListChecks size={14} />Scores are versioned and explainable.</span>
        <span className="inline-flex items-center gap-1.5"><Bookmark size={14} />Your conversations are saved to your account.</span>
        <Link to="/career/documents" className="inline-flex items-center gap-1.5 font-semibold text-[#1F9C86]"><FileText size={14} />Open document studio</Link>
      </div>
    </div>
  );
}

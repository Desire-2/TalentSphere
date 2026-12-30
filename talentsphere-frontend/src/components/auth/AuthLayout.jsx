import BrandLockup from './BrandLockup';
import BridgeScene from './BridgeScene';

/**
 * Shared authentication shell for every AfriTech Bridge auth page.
 *
 * Desktop: split composition — navy brand panel with the "Bridge of
 * Opportunity" 3D scene and supporting message on one side, the form on a
 * clean white/stone surface on the other. Mobile: the 3D scene is dropped
 * for performance and a compact brand header preserves the identity.
 */
const AuthLayout = ({
  children,
  wide = false,
  topAlign = false,
  eyebrow,
  brandTitle = (
    <>
      Technology builds <em>bridges</em> to opportunity.
    </>
  ),
  brandSubtitle = 'AfriTech Bridge connects talent, technology and verified opportunity across Africa — with explainable matches and documents built from your real profile.',
  brandFootnote = 'Sessions are protected. Your data stays yours.',
  mobileTagline = 'Technology builds bridges to opportunity.'
}) => (
  <div className="authx">
    <div className={`authx-grid${wide ? ' authx-grid-wide' : ''}`}>
      {/* Brand panel — desktop only. */}
      <aside className="authx-brandcol">
        <div>
          <BrandLockup onNavy />
        </div>

        <div className="authx-brand-mid">
          <BridgeScene />
        </div>

        <div className="authx-brand-copy">
          {eyebrow && <span className="authx-brand-eyebrow">{eyebrow}</span>}
          <h1 className="authx-brand-title">{brandTitle}</h1>
          <p className="authx-brand-sub">{brandSubtitle}</p>
          <p className="authx-brand-foot">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
            </svg>
            {brandFootnote}
          </p>
        </div>
      </aside>

      {/* Form column. */}
      <main className={`authx-main${topAlign ? ' authx-main-top' : ''}`}>
        <div className="authx-main-scroll">
          <header className="authx-mobile-head">
            <BrandLockup />
            <span className="authx-mobile-tag">{mobileTagline}</span>
          </header>
          {children}
        </div>
      </main>
    </div>
  </div>
);

export default AuthLayout;
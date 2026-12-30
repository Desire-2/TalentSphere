import { Link } from 'react-router-dom';

/**
 * Official AfriTech Bridge brand lockup. Uses the real logo asset
 * (/logo-192.png) untouched — never redrawn or restyled.
 */
const BrandLockup = ({ to = '/', onNavy = false, showTagline = true }) => (
  <Link to={to} className={`authx-lockup${onNavy ? ' authx-lockup-onnavy' : ''}`}>
    <img src="/logo-192.png" alt="" />
    <span className="authx-lockup-text">
      <span className="authx-lockup-name">
        AfriTech <span>Bridge</span>
      </span>
      {showTagline && <span className="authx-lockup-tag">Opportunities</span>}
    </span>
  </Link>
);

export default BrandLockup;
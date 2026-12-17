import { Link } from 'react-router-dom';
import { Mail, Phone, MapPin, ArrowUpRight } from 'lucide-react';
import { openCookieConsent } from '../../utils/consent';

const LINK = 'text-[13.5px] text-[#5D6370] no-underline transition-colors hover:text-[#101319]';
const HEADING = 'text-[11px] font-semibold uppercase tracking-[0.16em] text-[#101319]';

const Footer = () => {
  return (
    <footer className="atlas-ui border-t border-[#101319]/8 bg-[#F6F6F4] text-[#3C414C]">
      <div className="mx-auto w-full max-w-[1280px] px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
        <div className="grid grid-cols-1 gap-10 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1fr]">
          {/* Brand */}
          <div className="space-y-5">
            <Link to="/" className="flex items-center gap-2.5">
              <img
                src="/logo-192.png"
                alt="AfriTech Bridge"
                className="h-10 w-10 rounded-[10px] object-contain"
              />
              <span className="flex flex-col leading-none">
                <span className="atlas-wordmark-text text-[17px]">AfriTech <span>Bridge</span></span>
                <span className="mt-1 text-[10px] font-medium uppercase tracking-[0.16em] text-[#5D6370]">
                  Opportunities
                </span>
              </span>
            </Link>
            <p className="max-w-xs text-[13.5px] leading-relaxed text-[#5D6370]">
              Opportunity discovery, preparation and honest progress for African talent — with an AI career agent that works from your real profile.
            </p>
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-[13px] text-[#5D6370]">
                <Mail className="h-4 w-4 flex-shrink-0" />
                <span className="truncate">support@afritechopportunities.com</span>
              </div>
              <div className="flex items-center gap-2 text-[13px] text-[#5D6370]">
                <Phone className="h-4 w-4 flex-shrink-0" />
                <span>+250 780 784 924</span>
              </div>
              <div className="flex items-center gap-2 text-[13px] text-[#5D6370]">
                <MapPin className="h-4 w-4 flex-shrink-0" />
                <span>Kigali, Rwanda</span>
              </div>
            </div>
          </div>

          {/* For candidates */}
          <div className="space-y-4">
            <h3 className={HEADING}>For candidates</h3>
            <ul className="space-y-2.5">
              <li><Link to="/discover" className={LINK}>Discover opportunities</Link></li>
              <li><Link to="/career" className={LINK}>Career workspace</Link></li>
              <li><Link to="/career/agent" className={LINK}>AI career agent</Link></li>
              <li><Link to="/career/documents" className={LINK}>CV &amp; document studio</Link></li>
              <li><Link to="/career/development" className={LINK}>Career development</Link></li>
              <li><Link to="/companies" className={LINK}>Company directory</Link></li>
            </ul>
          </div>

          {/* For employers */}
          <div className="space-y-4">
            <h3 className={HEADING}>For employers</h3>
            <ul className="space-y-2.5">
              <li><Link to="/employer/jobs/post" className={LINK}>Post an opportunity</Link></li>
              <li><Link to="/employer/dashboard" className={LINK}>Employer dashboard</Link></li>
              <li><Link to="/companies" className={LINK}>Company directory</Link></li>
              <li><Link to="/discover" className={LINK}>Browse opportunities</Link></li>
            </ul>
          </div>

          {/* Company */}
          <div className="space-y-4">
            <h3 className={HEADING}>Company</h3>
            <ul className="space-y-2.5">
              <li><a href="https://afritechbridge.online" className={`${LINK} inline-flex items-center gap-1`} target="_blank" rel="noreferrer">About AfriTech Bridge <ArrowUpRight className="h-3.5 w-3.5" /></a></li>
              <li><a href="mailto:support@afritechopportunities.com" className={LINK}>Contact support</a></li>
              <li>
                <a href="https://jobs.afritechbridge.online" className={`${LINK} inline-flex items-center gap-1`} target="_blank" rel="noreferrer">
                  Production portal <ArrowUpRight className="h-3.5 w-3.5" />
                </a>
              </li>
            </ul>
          </div>
        </div>

        {/* Bottom */}
        <div className="mt-12 flex flex-col items-start justify-between gap-4 border-t border-[#101319]/8 pt-6 sm:flex-row sm:items-center">
          <p className="text-[12px] text-[#5D6370]">
            © {new Date().getFullYear()} AfriTech Opportunities. All rights reserved. Powered by AfriTech Bridge.
          </p>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            <Link to="/privacy" className={LINK}>Privacy policy</Link>
            <Link to="/terms" className={LINK}>Terms of service</Link>
            <Link to="/cookies" className={LINK}>Cookie policy</Link>
            <button type="button" className={`${LINK} text-left`} onClick={openCookieConsent}>
              Cookie preferences
            </button>
          </div>
        </div>
      </div>
    </footer>
  );
};

export default Footer;

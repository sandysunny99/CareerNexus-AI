'use client';

/**
 * SkillBridge shell: theme provider (light "paper" / dark "command centre"),
 * sticky blurred nav and compact footer. Added for SkillBridge ATS.
 */

import * as React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Moon, Sun } from '@phosphor-icons/react';
import { Icon3D } from '@/components/skillbridge/icons3d';

type Theme = 'light' | 'dark';
const STORAGE_KEY = 'skillbridge-theme';

function readStoredTheme(): Theme | null {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return v === 'light' || v === 'dark' ? v : null;
  } catch {
    return null;
  }
}

export function SkillBridgeShell({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = React.useState<Theme>('light');
  const pathname = usePathname();

  React.useEffect(() => {
    const stored = readStoredTheme();
    if (stored) setTheme(stored);
    else if (window.matchMedia?.('(prefers-color-scheme: dark)').matches) setTheme('dark');
  }, []);

  const toggle = () => {
    const next: Theme = theme === 'light' ? 'dark' : 'light';
    setTheme(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* storage unavailable: the choice lasts for this page only */
    }
  };

  const links: { href: string; label: string; hideSm?: boolean }[] = [
    { href: '/', label: 'Home' },
    { href: '/skillbridge', label: 'Workspace' },
    { href: '/agents', label: 'Agents' },
    { href: '/dashboard', label: 'Resume tailoring', hideSm: true },
  ];

  return (
    <div className="sb-root" data-theme={theme}>
      <a href="#sb-main" className="sb-visually-hidden">
        Skip to content
      </a>
      <header className="sb-nav">
        <div className="sb-container sb-nav-inner">
          <Link href="/" className="sb-brand" aria-label="SkillBridge ATS home">
            <Icon3D name="compass" size={30} />
            <span className="sb-brand-text">SkillBridge ATS</span>
          </Link>
          <nav className="sb-nav-links" aria-label="Main">
            {links.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                className={l.hideSm ? 'sb-nav-link sb-hide-sm' : 'sb-nav-link'}
                aria-current={pathname === l.href ? 'page' : undefined}
              >
                {l.label}
              </Link>
            ))}
            <button
              type="button"
              className="sb-btn sb-btn-ghost sb-btn-sm"
              onClick={toggle}
              aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
            >
              {theme === 'light' ? <Moon aria-hidden /> : <Sun aria-hidden />}
            </button>
          </nav>
        </div>
      </header>
      <main id="sb-main">{children}</main>
      <footer className="sb-footer">
        <div
          className="sb-container"
          style={{ display: 'flex', flexWrap: 'wrap', gap: 16, justifyContent: 'space-between' }}
        >
          <span>SkillBridge ATS · M.Tech project · built on Resume Matcher (Apache-2.0)</span>
          <span>
            Runs locally. Resumes stay on this computer; custom datasets live in
            apps/backend/data/skillbridge.
          </span>
        </div>
      </footer>
    </div>
  );
}

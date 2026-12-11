/**
 * Layout for the SkillBridge ATS pages (landing + workspace). Uses its own
 * theme (skillbridge.css) instead of the inherited Swiss style.
 */

import './skillbridge.css';
import { SkillBridgeShell } from '@/components/skillbridge/shell';

export default function SkillBridgeLayout({ children }: { children: React.ReactNode }) {
  return <SkillBridgeShell>{children}</SkillBridgeShell>;
}

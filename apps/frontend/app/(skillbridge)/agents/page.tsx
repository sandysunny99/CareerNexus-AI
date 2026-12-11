import type { Metadata } from 'next';
import { CommandCenter } from '@/components/skillbridge/command-center';

export const metadata: Metadata = { title: 'Agent Command Center · CareerNexus AI' };

export default function AgentsPage() {
  return <CommandCenter />;
}

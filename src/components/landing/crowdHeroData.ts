export type IntentCategory = 'signal' | 'outcome';

export interface SignalBeat {
  id: string;
  signalLabel: string;
  signalContext: string;
  reasoningTag: string;
  reasoningPrimary: string;
  reasoningSecondary?: string;
  outcomeLabel: string;
}

export interface CrowdCharacterSpec {
  id: number;
  variant: number;
  layer: 0 | 1 | 2; // 0 = far, 1 = mid, 2 = near
  initialXRatio: number; // 0..1 across container width
  direction: 1 | -1;
  speedPxPerSec: number;
  bobPhase: number;
}

export const VIDUR_SIGNAL_BEATS: SignalBeat[] = [
  {
    id: 'hiring-surge',
    signalLabel: 'Hiring Surge',
    signalContext: 'Scaling outbound sales team',
    reasoningTag: 'INTENT SCORE · 94',
    reasoningPrimary: 'Detected: Scaling outbound sales team.',
    reasoningSecondary: 'WHY NOW: Recent hiring activity and increased buying intent.',
    outcomeLabel: 'Meeting Booked',
  },
  {
    id: 'voice-hook',
    signalLabel: 'Pricing Page Visit',
    signalContext: 'Repeated enterprise tier review',
    reasoningTag: 'VOICE BDR · OPENING HOOK',
    reasoningPrimary:
      "Noticed you're expanding your sales team. How are you currently handling outbound conversations?",
    outcomeLabel: 'Qualified Lead',
  },
  {
    id: 'funding-announced',
    signalLabel: 'Funding Announced',
    signalContext: 'New GTM expansion mandate',
    reasoningTag: 'INTENT SCORE · 91',
    reasoningPrimary: 'Detected: Series B expansion & GTM ramp.',
    reasoningSecondary: 'WHY NOW: New revenue targets require sub-60s lead response.',
    outcomeLabel: 'Budget Confirmed',
  },
  {
    id: 'tech-stack-change',
    signalLabel: 'Technology Stack Change',
    signalContext: 'CRM & dialer modernization',
    reasoningTag: 'VOICE BDR · DISCOVERY',
    reasoningPrimary:
      'Saw your team evaluating modern CRM workflows — open to automating initial qualification calls?',
    outcomeLabel: 'Calendly Sent',
  },
  {
    id: 'expansion-signal',
    signalLabel: 'Expansion Signal',
    signalContext: 'New regional territory launch',
    reasoningTag: 'INTENT SCORE · 89',
    reasoningPrimary: 'Detected: Multi-region pipeline expansion.',
    reasoningSecondary: 'WHY NOW: Outbound coverage needed across new buyer segments.',
    outcomeLabel: 'Positive Response',
  },
];

/**
 * Generates deterministic multi-depth crowd specs without external image URLs.
 */
export function buildCrowdSpecs(count: number): CrowdCharacterSpec[] {
  const speedsByLayer: Record<0 | 1 | 2, number> = {
    0: 14,
    1: 22,
    2: 30,
  };

  return Array.from({ length: count }, (_, idx) => {
    const layer = (idx % 3) as 0 | 1 | 2;
    const direction: 1 | -1 = idx % 2 === 0 ? 1 : -1;
    const speedJitter = ((idx * 7) % 5) * 1.6;
    return {
      id: idx,
      variant: idx % 6,
      layer,
      initialXRatio: (idx + 0.5) / count,
      direction,
      speedPxPerSec: speedsByLayer[layer] + speedJitter,
      bobPhase: (idx * 1.17) % (Math.PI * 2),
    };
  });
}

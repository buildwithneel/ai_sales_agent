export type CurtainState = 'RAISED' | 'CURTAIN_DROPPING' | 'COMPLETED';

export type CurtainEvent = 'DROP_CURTAIN' | 'CURTAIN_EXITED_BOTTOM';

const VALID_TRANSITIONS: Record<CurtainState, Partial<Record<CurtainEvent, CurtainState>>> = {
  RAISED: {
    DROP_CURTAIN: 'CURTAIN_DROPPING',
  },
  CURTAIN_DROPPING: {
    CURTAIN_EXITED_BOTTOM: 'COMPLETED',
  },
  COMPLETED: {},
};

export function transitionCurtainState(
  current: CurtainState,
  event: CurtainEvent
): CurtainState {
  const next = VALID_TRANSITIONS[current]?.[event];
  return next ?? current;
}

export function canAcceptUserControls(state: CurtainState): boolean {
  return state === 'RAISED';
}

export function isDropSequenceActive(state: CurtainState): boolean {
  return state === 'CURTAIN_DROPPING' || state === 'COMPLETED';
}

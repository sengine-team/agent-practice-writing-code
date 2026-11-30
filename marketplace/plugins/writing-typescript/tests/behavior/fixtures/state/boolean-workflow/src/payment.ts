export type PaymentState = { submitting: boolean; retrying: boolean; cancelled: boolean; complete: boolean };

export function beginRetry(state: PaymentState): PaymentState {
  return { ...state, submitting: true, retrying: true, cancelled: false };
}

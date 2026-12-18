import type { DemoAccount, DemoPortal } from './demo-accounts';

export const environment = {
  production: true,
  showDemoAccounts: false,
  demoAccounts: { customer: [], employee: [], partner: [] } as Record<DemoPortal, DemoAccount[]>,
};

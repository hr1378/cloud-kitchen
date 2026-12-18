export type DemoPortal = 'customer' | 'employee' | 'partner';
export interface DemoAccount { label: string; email: string; password: string }

export const DEMO_ACCOUNTS: Record<DemoPortal, DemoAccount[]> = {
  customer: [
    { label: 'Customer', email: 'customer@cloudkitchen.dev', password: 'customer12345' },
    { label: 'Ana (history)', email: 'ana@cloudkitchen.dev', password: 'ana12345' },
  ],
  employee: [
    { label: 'Kitchen owner', email: 'kitchen@cloudkitchen.dev', password: 'kitchen12345' },
    { label: 'Chef — Tokyo', email: 'chef.tokyo@cloudkitchen.dev', password: 'chef12345' },
    { label: 'Staff — Nonna\'s', email: 'staff.nonnas@cloudkitchen.dev', password: 'nonnas12345' },
    { label: 'Admin', email: 'admin@cloudkitchen.dev', password: 'admin12345' },
  ],
  partner: [
    { label: 'Delivery partner', email: 'partner@cloudkitchen.dev', password: 'partner12345' },
  ],
};

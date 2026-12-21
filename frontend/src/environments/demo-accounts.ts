export type DemoPortal = 'customer' | 'employee' | 'partner';
export interface DemoAccount { label: string; email: string; password: string }

export const DEMO_ACCOUNTS: Record<DemoPortal, DemoAccount[]> = {
  customer: [
    { label: 'Customer (fresh)', email: 'customer@cloudkitchen.dev', password: 'customer12345' },
    { label: 'Ana (history + live)', email: 'ana@cloudkitchen.dev', password: 'ana12345' },
    { label: 'Bob (BBQ & Pasta)', email: 'bob@cloudkitchen.dev', password: 'bob12345' },
    { label: 'Eve (Salads · preparing)', email: 'eve@cloudkitchen.dev', password: 'eve12345' },
    { label: 'Farid (Ready order)', email: 'farid@cloudkitchen.dev', password: 'farid12345' },
    { label: 'Gina (Saved cart + cancelled)', email: 'gina@cloudkitchen.dev', password: 'gina12345' },
  ],
  employee: [
    { label: 'Owner — Downtown', email: 'kitchen@cloudkitchen.dev', password: 'kitchen12345' },
    { label: 'Owner — Smokey J\'s', email: 'staff.smokey@cloudkitchen.dev', password: 'smokey12345' },
    { label: 'Owner — Salad Central', email: 'staff.salad@cloudkitchen.dev', password: 'salad12345' },
    { label: 'Owner — Nonna\'s', email: 'staff.nonnas@cloudkitchen.dev', password: 'nonnas12345' },
    { label: 'Chef — Tokyo', email: 'chef.tokyo@cloudkitchen.dev', password: 'chef12345' },
    { label: 'Chef — Smokey J\'s', email: 'chef.smokey@cloudkitchen.dev', password: 'chef12345' },
    { label: 'Chef — Salad Central', email: 'chef.salad@cloudkitchen.dev', password: 'chef12345' },
    { label: 'Admin', email: 'admin@cloudkitchen.dev', password: 'admin12345' },
    { label: 'Ops Admin', email: 'ops.admin@cloudkitchen.dev', password: 'opsadmin12345' },
  ],
  partner: [
    { label: 'Courier (E-bike · max 3)', email: 'partner@cloudkitchen.dev', password: 'partner12345' },
    { label: 'Maya (Scooter · max 4)', email: 'partner.scooter@cloudkitchen.dev', password: 'partner12345' },
    { label: 'Marcus (Car · max 6)', email: 'partner.car@cloudkitchen.dev', password: 'partner12345' },
    { label: 'Sam (Bike · max 2)', email: 'partner.bike@cloudkitchen.dev', password: 'partner12345' },
  ],
};

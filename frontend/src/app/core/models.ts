export interface Brand {
  id: number;
  name: string;
  slug: string;
}

export interface Kitchen {
  id: number;
  brand: Brand | null;
  name: string;
  slug: string;
  address: string;
  is_open: boolean;
  avg_prep_minutes: number;
  delivery_fee: string;
  min_order_amount: string;
  categories?: MenuCategory[];
}

export interface MenuOption {
  id: number;
  name: string;
  price_delta: string;
}

export interface OptionGroup {
  id: number;
  name: string;
  min_select: number;
  max_select: number;
  options: MenuOption[];
}

export interface MenuItem {
  id: number;
  name: string;
  description: string | null;
  price: string;
  image_url: string | null;
  prep_time_minutes: number;
  is_available?: boolean;
  option_groups: OptionGroup[];
}

export interface MenuCategory {
  id: number;
  name: string;
  sort_order: number;
  items: MenuItem[];
}

export interface SelectedOption {
  group_id: number;
  option_id: number;
}

export interface CartLine {
  menu_item_id: number;
  name: string;
  unit_price: string;
  quantity: number;
  options: SelectedOption[];
  options_label: string;
  notes?: string;
}

export interface OrderItem {
  id: number;
  menu_item_id: number;
  name: string;
  quantity: number;
  unit_price: string;
  options: { group: string; name: string; price_delta: string }[];
  line_total: string;
  notes: string | null;
}

export interface OrderEvent {
  id: number;
  from_status: string | null;
  to_status: string;
  actor: string;
  note: string | null;
  created_at: string | null;
}

export interface Order {
  id: number;
  order_number: string;
  kitchen_id: number;
  kitchen_name: string | null;
  status: string;
  version: number;
  delivery_address: Record<string, string>;
  delivery_notes: string | null;
  subtotal: string;
  delivery_fee: string;
  tax_amount: string;
  discount_amount: string;
  total: string;
  currency: string;
  estimated_ready_at: string | null;
  cancelled_reason: string | null;
  created_at: string | null;
  updated_at: string | null;
  items: OrderItem[];
  events?: OrderEvent[];
  payment?: { status: string; provider: string; amount: string };
}

export interface CheckoutResult {
  order: Order;
  checkout_url: string;
}

export interface Quote {
  subtotal: string;
  delivery_fee: string;
  discount_amount?: string;
  promo_code?: string | null;
  tax_amount: string;
  total: string;
  currency: string;
}

export const ORDER_STATUS_FLOW = [
  'PENDING', 'CONFIRMED', 'PREPARING', 'READY', 'OUT_FOR_DELIVERY', 'DELIVERED',
];

export const NEXT_STATUS: Record<string, string> = {
  PENDING: 'CONFIRMED',
  CONFIRMED: 'PREPARING',
  PREPARING: 'READY',
  READY: 'OUT_FOR_DELIVERY',
  OUT_FOR_DELIVERY: 'DELIVERED',
};

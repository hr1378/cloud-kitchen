import { Routes } from '@angular/router';
import { MenuComponent } from './menu/menu.component';
import { CheckoutComponent } from './checkout/checkout.component';
import { OrderTrackingComponent } from './order-tracking/order-tracking.component';
import { OrderHistoryComponent } from './order-history/order-history.component';
import { KitchenQueueComponent } from './kitchen-queue/kitchen-queue.component';
import { LoginComponent } from './login/login.component';
import { PartnerComponent } from './partner/partner.component';
import { AdminComponent } from './admin/admin.component';
import { DashboardComponent } from './dashboard/dashboard.component';
import { OpsComponent } from './ops/ops.component';
import { RestaurantsComponent } from './restaurants/restaurants.component';

export const routes: Routes = [
  { path: '', redirectTo: 'restaurants', pathMatch: 'full' },
  { path: 'restaurants', component: RestaurantsComponent },
  { path: 'kitchens', redirectTo: 'restaurants', pathMatch: 'full' },
  { path: 'login', component: LoginComponent },
  { path: 'partner', component: PartnerComponent },
  { path: 'admin', component: AdminComponent },
  { path: 'dashboard', component: DashboardComponent },
  { path: 'ops', component: OpsComponent },
  { path: 'kitchens/:id', component: MenuComponent },
  { path: 'cart', component: CheckoutComponent, data: { requiresCustomer: true } },
  { path: 'orders', component: OrderHistoryComponent },
  { path: 'orders/checkout', component: CheckoutComponent, data: { requiresCustomer: true } },
  { path: 'orders/:id', component: OrderTrackingComponent },
  { path: 'kitchen/:kitchenId', component: KitchenQueueComponent },
  { path: '**', redirectTo: '' },
];

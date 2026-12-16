import { Routes } from '@angular/router';
import { KitchensComponent } from './kitchens/kitchens.component';
import { MenuComponent } from './menu/menu.component';
import { CheckoutComponent } from './checkout/checkout.component';
import { OrderTrackingComponent } from './order-tracking/order-tracking.component';
import { KitchenQueueComponent } from './kitchen-queue/kitchen-queue.component';
import { LoginComponent } from './login/login.component';
import { SearchComponent } from './search/search.component';
import { PartnerComponent } from './partner/partner.component';
import { AdminComponent } from './admin/admin.component';
import { DashboardComponent } from './dashboard/dashboard.component';
import { RestaurantsComponent } from './restaurants/restaurants.component';

export const routes: Routes = [
  { path: '', component: KitchensComponent },
  { path: 'restaurants', component: RestaurantsComponent },
  { path: 'login', component: LoginComponent },
  { path: 'search', component: SearchComponent },
  { path: 'partner', component: PartnerComponent },
  { path: 'admin', component: AdminComponent },
  { path: 'dashboard', component: DashboardComponent },
  { path: 'kitchens/:id', component: MenuComponent },
  { path: 'cart', component: CheckoutComponent },
  { path: 'orders/:id', component: OrderTrackingComponent },
  { path: 'kitchen/:kitchenId', component: KitchenQueueComponent },
  { path: '**', redirectTo: '' },
];

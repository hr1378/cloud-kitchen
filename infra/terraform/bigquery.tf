# Single BigQuery dataset & orders table for Looker Studio reporting

resource "google_bigquery_dataset" "analytics" {
  dataset_id    = var.bigquery_dataset_id
  friendly_name = "Cloud Kitchen Analytics"
  description   = "Single analytics dataset for Looker Studio reporting."
  location      = var.region
  labels        = local.common_labels

  delete_contents_on_destroy = true

  depends_on = [google_project_service.apis]
}

resource "google_bigquery_table" "orders" {
  dataset_id          = google_bigquery_dataset.analytics.dataset_id
  table_id            = "orders"
  deletion_protection = false
  labels              = local.common_labels

  schema = jsonencode([
    { name = "order_id", type = "STRING", mode = "REQUIRED" },
    { name = "kitchen", type = "STRING", mode = "REQUIRED" },
    { name = "item", type = "STRING", mode = "REQUIRED" },
    { name = "category", type = "STRING", mode = "REQUIRED" },
    { name = "status", type = "STRING", mode = "REQUIRED" },
    { name = "amount_usd", type = "FLOAT", mode = "REQUIRED" },
    { name = "order_date", type = "DATE", mode = "REQUIRED" },
  ])
}

resource "random_id" "bq_seed_suffix" {
  count       = var.bigquery_seed_sample_data ? 1 : 0
  byte_length = 4
}

# Optional: populate 10 sample rows so Looker Studio works immediately after apply
resource "google_bigquery_job" "seed_sample_orders" {
  count    = var.bigquery_seed_sample_data ? 1 : 0
  job_id   = "ck-seed-orders-${random_id.bq_seed_suffix[0].hex}"
  location = var.region

  query {
    query = <<-SQL
      INSERT INTO `${var.project_id}.${google_bigquery_dataset.analytics.dataset_id}.${google_bigquery_table.orders.table_id}`
        (order_id, kitchen, item, category, status, amount_usd, order_date)
      VALUES
        ('ORD-1001', 'Downtown Kitchen', 'Chicken Tikka Bowl', 'Bowls',   'delivered', 14.50, DATE '2026-12-14'),
        ('ORD-1002', 'Midtown Kitchen',  'Margherita Pizza',   'Pizza',   'delivered', 16.00, DATE '2026-12-15'),
        ('ORD-1003', 'Downtown Kitchen', 'Paneer Wrap',        'Wraps',   'delivered', 11.25, DATE '2026-12-15'),
        ('ORD-1004', 'Westside Kitchen', 'Beef Burger Combo',  'Burgers', 'delivered', 15.75, DATE '2026-12-16'),
        ('ORD-1005', 'Midtown Kitchen',  'Caesar Salad',       'Salads',  'cancelled', 10.50, DATE '2026-12-17'),
        ('ORD-1006', 'Downtown Kitchen', 'Butter Chicken',     'Bowls',   'delivered', 17.00, DATE '2026-12-18'),
        ('ORD-1007', 'Westside Kitchen', 'Veggie Taco Trio',   'Tacos',   'delivered', 13.00, DATE '2026-12-19'),
        ('ORD-1008', 'Midtown Kitchen',  'Pepperoni Pizza',    'Pizza',   'preparing', 18.50, DATE '2026-12-20'),
        ('ORD-1009', 'Westside Kitchen', 'Falafel Bowl',       'Bowls',   'delivered', 13.75, DATE '2026-12-21'),
        ('ORD-1010', 'Downtown Kitchen', 'Spicy Ramen',        'Noodles', 'delivered', 15.25, DATE '2026-12-22')
    SQL

    use_legacy_sql     = false
    create_disposition = ""
    write_disposition  = ""
  }

  depends_on = [google_bigquery_table.orders]
}

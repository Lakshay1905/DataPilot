-- ============================================================
-- DataPilot :: Additional Indexes
-- Northwind ships with PKs/FKs but is missing several indexes
-- that matter for analytical (join-heavy, filter-heavy) workloads.
-- ============================================================

-- orders: frequently filtered/joined by customer, employee, shipper, date
CREATE INDEX IF NOT EXISTS idx_orders_customer_id   ON orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_employee_id    ON orders (employee_id);
CREATE INDEX IF NOT EXISTS idx_orders_ship_via        ON orders (ship_via);
CREATE INDEX IF NOT EXISTS idx_orders_order_date      ON orders (order_date);
CREATE INDEX IF NOT EXISTS idx_orders_ship_country     ON orders (ship_country);

-- order_details: product_id is the 2nd column of the composite PK,
-- so lookups/joins keyed purely on product_id benefit from their own index
CREATE INDEX IF NOT EXISTS idx_order_details_product_id ON order_details (product_id);

-- products: filtered/joined by category and supplier constantly
CREATE INDEX IF NOT EXISTS idx_products_category_id ON products (category_id);
CREATE INDEX IF NOT EXISTS idx_products_supplier_id ON products (supplier_id);

-- customers: analytical questions frequently group by geography
CREATE INDEX IF NOT EXISTS idx_customers_country ON customers (country);
CREATE INDEX IF NOT EXISTS idx_customers_region  ON customers (region);

-- employee_territories / territories: used for regional attribution
CREATE INDEX IF NOT EXISTS idx_employee_territories_employee_id  ON employee_territories (employee_id);
CREATE INDEX IF NOT EXISTS idx_employee_territories_territory_id ON employee_territories (territory_id);
CREATE INDEX IF NOT EXISTS idx_territories_region_id              ON territories (region_id);

ANALYZE;

-- ============================================================
-- DataPilot :: Analytical Views
-- These pre-compute the recurring business metric (line-item
-- revenue) and expose convenient date parts so the SQL-generation
-- layer doesn't have to re-derive them in every generated query.
-- ============================================================

-- One row per order line item, with revenue and date parts pre-computed.
CREATE OR REPLACE VIEW v_order_line_items AS
SELECT
    od.order_id,
    od.product_id,
    p.product_name,
    p.category_id,
    c.category_name,
    p.supplier_id,
    s.company_name           AS supplier_name,
    od.unit_price,
    od.quantity,
    od.discount,
    ROUND((od.unit_price * od.quantity * (1 - od.discount))::numeric, 2) AS revenue,
    o.customer_id,
    cu.company_name          AS customer_name,
    cu.country                AS customer_country,
    cu.region                  AS customer_region,
    o.employee_id,
    e.first_name || ' ' || e.last_name AS employee_name,
    o.order_date,
    o.shipped_date,
    o.ship_country,
    o.ship_region,
    o.ship_via,
    sh.company_name          AS shipper_name,
    EXTRACT(YEAR FROM o.order_date)::int     AS order_year,
    EXTRACT(QUARTER FROM o.order_date)::int  AS order_quarter,
    EXTRACT(MONTH FROM o.order_date)::int    AS order_month,
    DATE_TRUNC('month', o.order_date)::date  AS order_month_start
FROM order_details od
JOIN orders o      ON o.order_id = od.order_id
JOIN products p    ON p.product_id = od.product_id
LEFT JOIN categories c ON c.category_id = p.category_id
LEFT JOIN suppliers s  ON s.supplier_id = p.supplier_id
LEFT JOIN customers cu ON cu.customer_id = o.customer_id
LEFT JOIN employees e  ON e.employee_id = o.employee_id
LEFT JOIN shippers sh  ON sh.shipper_id = o.ship_via;

COMMENT ON VIEW v_order_line_items IS
  'Grain: one row per order line item. Pre-joins order/product/customer/employee/shipper '
  'and pre-computes revenue = unit_price * quantity * (1 - discount). '
  'Primary fact table for revenue, sales, product, category, customer and regional analysis.';

-- Order-level rollup (one row per order): total revenue, item count, freight.
CREATE OR REPLACE VIEW v_order_summary AS
SELECT
    o.order_id,
    o.customer_id,
    cu.company_name AS customer_name,
    cu.country       AS customer_country,
    o.employee_id,
    o.order_date,
    o.shipped_date,
    o.required_date,
    o.freight,
    o.ship_country,
    o.ship_region,
    COUNT(od.product_id)                                            AS line_item_count,
    SUM(od.quantity)                                                 AS total_units,
    ROUND(SUM(od.unit_price * od.quantity * (1 - od.discount))::numeric, 2) AS order_revenue
FROM orders o
JOIN order_details od ON od.order_id = o.order_id
LEFT JOIN customers cu ON cu.customer_id = o.customer_id
GROUP BY o.order_id, o.customer_id, cu.company_name, cu.country,
         o.employee_id, o.order_date, o.shipped_date, o.required_date,
         o.freight, o.ship_country, o.ship_region;

COMMENT ON VIEW v_order_summary IS
  'Grain: one row per order. Total revenue, unit count and freight per order. '
  'Use for order-level KPIs like average order value.';

-- Monthly revenue rollup — the most common time-series query.
CREATE OR REPLACE VIEW v_monthly_revenue AS
SELECT
    order_month_start,
    order_year,
    order_month,
    COUNT(DISTINCT order_id)          AS order_count,
    ROUND(SUM(revenue)::numeric, 2)   AS total_revenue
FROM v_order_line_items
GROUP BY order_month_start, order_year, order_month
ORDER BY order_month_start;

COMMENT ON VIEW v_monthly_revenue IS
  'Grain: one row per calendar month. Pre-aggregated revenue and order counts for trend analysis.';

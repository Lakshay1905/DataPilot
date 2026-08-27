"""
DataPilot :: Business metadata layer.

Raw database introspection (table/column names, types, FKs) tells an LLM
*what exists* but not *what it means* or *which columns actually answer a
business question*. This module is the hand-curated layer that adds that
context: plain-English descriptions, which columns are "metrics" vs
"dimensions", and which tables are the primary source for common
question categories.

This is intentionally maintained by a human (or reviewed after an LLM
draft) rather than generated at request time — it changes rarely and
its accuracy matters a lot more than its coverage.
"""

TABLE_DESCRIPTIONS: dict[str, str] = {
    "orders": "One row per customer order (header info: who ordered, when, "
              "shipping details). Does not contain revenue directly — join "
              "to order_details for line-item amounts.",
    "order_details": "One row per product line item within an order "
                      "(quantity, unit price, discount). This is the "
                      "transactional fact table revenue is computed from.",
    "products": "Product catalog: name, category, supplier, price, stock levels.",
    "categories": "Product category lookup (e.g. Beverages, Condiments, Produce).",
    "customers": "Customer/company master data including country and region.",
    "employees": "Sales employees who own orders (can be treated as sales reps).",
    "suppliers": "Vendors that supply products.",
    "shippers": "Carriers used to ship orders.",
    "region": "Broad sales regions (e.g. Eastern, Western) used to group territories.",
    "territories": "Sales territories, each belonging to one region.",
    "employee_territories": "Many-to-many link between employees and the "
                             "territories they cover.",
    "v_order_line_items": "PRE-JOINED, PRE-COMPUTED fact view: one row per "
                           "order line item with revenue already calculated "
                           "as unit_price * quantity * (1 - discount), plus "
                           "customer, product, category, employee, shipper "
                           "and date-part columns already attached. Prefer "
                           "this view over manually joining "
                           "orders/order_details/products/customers for "
                           "almost all revenue, sales, product, category, "
                           "customer and regional questions.",
    "v_order_summary": "PRE-AGGREGATED: one row per order with total "
                        "order_revenue, line_item_count and total_units. "
                        "Use for order-level KPIs like average order value.",
    "v_monthly_revenue": "PRE-AGGREGATED: one row per calendar month with "
                          "total_revenue and order_count. Use directly for "
                          "monthly trend / time-series questions instead of "
                          "aggregating v_order_line_items yourself.",
}

# Metrics: numeric columns that represent something worth aggregating
# (SUM/AVG/etc.), tagged with the aggregation that makes sense by default.
METRICS: dict[str, dict[str, str]] = {
    "v_order_line_items.revenue": {"agg": "SUM", "description": "Line-item revenue after discount."},
    "v_order_line_items.quantity": {"agg": "SUM", "description": "Units sold."},
    "v_order_line_items.discount": {"agg": "AVG", "description": "Discount fraction (0-1) applied to the line."},
    "v_order_summary.order_revenue": {"agg": "SUM", "description": "Total revenue for one order."},
    "v_order_summary.freight": {"agg": "SUM", "description": "Shipping cost charged for the order."},
    "v_monthly_revenue.total_revenue": {"agg": "SUM", "description": "Revenue for the calendar month."},
    "products.unit_price": {"agg": "AVG", "description": "List price of a product."},
    "products.units_in_stock": {"agg": "SUM", "description": "Current inventory count."},
}

# Dimensions: columns commonly used to GROUP BY / filter.
DIMENSIONS: dict[str, list[str]] = {
    "v_order_line_items": [
        "category_name", "product_name", "customer_name", "customer_country",
        "customer_region", "employee_name", "shipper_name",
        "order_year", "order_quarter", "order_month", "order_month_start",
    ],
    "v_order_summary": ["customer_name", "customer_country", "ship_country"],
    "products": ["category_id", "supplier_id", "discontinued"],
    "customers": ["country", "region"],
}

# Which tables/views are the primary source for a given question category.
# Used by the (Phase 2) metadata-retrieval step to shortlist relevant
# schema before calling the SQL-generation LLM.
QUESTION_CATEGORY_TABLES: dict[str, list[str]] = {
    "revenue": ["v_order_line_items", "v_order_summary", "v_monthly_revenue"],
    "sales": ["v_order_line_items", "v_order_summary", "orders", "order_details"],
    "products": ["products", "categories", "v_order_line_items"],
    "customers": ["customers", "v_order_line_items", "v_order_summary"],
    "regions": ["v_order_line_items", "customers", "region", "territories", "employee_territories"],
    "trends": ["v_monthly_revenue", "v_order_line_items"],
    "employees": ["employees", "v_order_line_items", "employee_territories"],
    "shipping": ["shippers", "v_order_summary", "orders"],
    "inventory": ["products", "suppliers", "categories"],
}

PRIMARY_KEY_METRIC = "v_order_line_items.revenue"  # DataPilot's default "revenue" metric

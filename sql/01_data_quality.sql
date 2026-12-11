-- =====================================================================
-- 01 数据质量检查
-- 目标：理解数据范围、检查空值、发现异常
-- 在 SQLite 中执行：sqlite3 data/processed/olist.db < sql/01_data_quality.sql
-- =====================================================================

.print '========================================'
.print 'Q1. 各表行数'
.print '========================================'
SELECT 'orders'        AS tbl, COUNT(*) AS rows FROM olist_orders_dataset
UNION ALL SELECT 'order_items', COUNT(*) FROM olist_order_items_dataset
UNION ALL SELECT 'order_payments', COUNT(*) FROM olist_order_payments_dataset
UNION ALL SELECT 'order_reviews', COUNT(*) FROM olist_order_reviews_dataset
UNION ALL SELECT 'customers', COUNT(*) FROM olist_customers_dataset
UNION ALL SELECT 'products', COUNT(*) FROM olist_products_dataset
UNION ALL SELECT 'sellers', COUNT(*) FROM olist_sellers_dataset;

.print ''
.print '========================================'
.print 'Q2. 订单时间范围'
.print '========================================'
SELECT
  MIN(order_purchase_timestamp)  AS first_order,
  MAX(order_purchase_timestamp)  AS last_order,
  ROUND((JULIANDAY(MAX(order_purchase_timestamp)) -
         JULIANDAY(MIN(order_purchase_timestamp))) / 30.0, 1) AS span_months
FROM olist_orders_dataset;

.print ''
.print '========================================'
.print 'Q3. 订单状态分布'
.print '========================================'
SELECT
  order_status,
  COUNT(*)                                    AS orders,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER(), 2) AS pct
FROM olist_orders_dataset
GROUP BY order_status
ORDER BY orders DESC;

.print ''
.print '========================================'
.print 'Q4. 关键字段空值检查（orders）'
.print '========================================'
SELECT
  SUM(CASE WHEN order_approved_at IS NULL THEN 1 ELSE 0 END)              AS null_approved,
  SUM(CASE WHEN order_delivered_carrier_date IS NULL THEN 1 ELSE 0 END)   AS null_carrier,
  SUM(CASE WHEN order_delivered_customer_date IS NULL THEN 1 ELSE 0 END)  AS null_customer_delivered,
  SUM(CASE WHEN order_estimated_delivery_date IS NULL THEN 1 ELSE 0 END)  AS null_estimated
FROM olist_orders_dataset;

.print ''
.print '========================================'
.print 'Q5. 订单项价格分布（识别异常值）'
.print '========================================'
-- SQLite 3.44+ 才支持 percentile_disc；本版本用窗口函数手动算分位点
-- 思路：给每行排序编号 rn，总行数 total，取 P10 即 rn = total*0.1 那行的 price
SELECT
  ROUND(MIN(price), 2)                    AS min_price,
  ROUND(AVG(price), 2)                    AS avg_price,
  ROUND(MIN(CASE WHEN rn = CAST(total * 0.5 AS INTEGER) THEN price END), 2) AS p50_price,   -- 中位数
  ROUND(MAX(price), 2)                    AS max_price
FROM (
  SELECT price,
         ROW_NUMBER() OVER (ORDER BY price) AS rn,
         COUNT(*) OVER ()                   AS total
  FROM olist_order_items_dataset
)

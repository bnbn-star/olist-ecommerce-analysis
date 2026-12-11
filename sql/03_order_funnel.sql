-- =====================================================================
-- 03 订单状态漏斗
-- 模拟真实电商漏斗：下单 → 审批 → 开票 → 处理 → 发货 → 送达
-- =====================================================================

.print '========================================'
.print 'Q1. 完整状态漏斗（全量订单）'
.print '========================================'
WITH funnel AS (
  SELECT 1 AS sort_order, '下单 created'      AS step, COUNT(*) AS n FROM olist_orders_dataset
  UNION ALL
  SELECT 2,               '审批 approved',    COUNT(*) FROM olist_orders_dataset WHERE order_status != 'created' AND order_approved_at IS NOT NULL
  UNION ALL
  SELECT 3,               '开票 invoiced',   COUNT(*) FROM olist_orders_dataset WHERE order_status IN ('invoiced','processing','shipped','delivered')
  UNION ALL
  SELECT 4,               '发货 shipped',    COUNT(*) FROM olist_orders_dataset WHERE order_status IN ('shipped','delivered')
  UNION ALL
  SELECT 5,               '送达 delivered',  COUNT(*) FROM olist_orders_dataset WHERE order_status = 'delivered'
  UNION ALL
  SELECT 6,               '评价 review',     COUNT(DISTINCT order_id) FROM olist_order_reviews_dataset
)
SELECT
  step,
  n,
  ROUND(100.0 * n / (SELECT n FROM funnel WHERE sort_order = 1), 1)    AS overall_pct,
  ROUND(100.0 * n / LAG(n) OVER (ORDER BY sort_order), 1)              AS step_conv_pct
FROM funnel
ORDER BY sort_order;

.print ''
.print '========================================'
.print 'Q2. 取消 vs 完成：按周趋势'
.print '========================================'
SELECT
  strftime('%Y-W%W', order_purchase_timestamp)                              AS week,
  COUNT(*)                                                                  AS total,
  SUM(CASE WHEN order_status = 'delivered' THEN 1 ELSE 0 END)               AS delivered,
  SUM(CASE WHEN order_status IN ('canceled','unavailable') THEN 1 ELSE 0 END) AS canceled,
  ROUND(100.0 * SUM(CASE WHEN order_status = 'delivered' THEN 1 ELSE 0 END) / COUNT(*), 1) AS deliver_rate
FROM olist_orders_dataset
GROUP BY week
ORDER BY week;

.print ''
.print '========================================'
.print 'Q3. 各品类取消率（定位风险品类）'
.print '========================================'
SELECT
  p.product_category_name                                                  AS category,
  COUNT(*)                                                                 AS total,
  SUM(CASE WHEN o.order_status IN ('canceled','unavailable') THEN 1 ELSE 0 END) AS canceled,
  ROUND(100.0 * SUM(CASE WHEN o.order_status IN ('canceled','unavailable') THEN 1 ELSE 0 END) / COUNT(*), 2) AS cancel_rate_pct
FROM olist_order_items_dataset oi
JOIN olist_orders_dataset o   ON oi.order_id = o.order_id
JOIN olist_products_dataset p ON oi.product_id = p.product_id
WHERE p.product_category_name IS NOT NULL
GROUP BY category
HAVING total >= 50
ORDER BY cancel_rate_pct DESC
LIMIT 15;

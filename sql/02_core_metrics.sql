-- =====================================================================
-- 02 核心指标体系：按月看 GMV、订单数、客单价、复购
-- =====================================================================

.print '========================================'
.print 'Q1. 核心指标总览（全周期）'
.print '========================================'
SELECT
  COUNT(DISTINCT o.order_id)                                                AS total_orders,
  SUM(oi.price + oi.freight_value)                                          AS total_gmv,
  ROUND(SUM(oi.price + oi.freight_value) / COUNT(DISTINCT o.order_id), 2)   AS aov,
  COUNT(DISTINCT c.customer_unique_id)                                      AS unique_customers,
  ROUND(SUM(CASE WHEN order_count >= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS repeat_rate_pct
FROM olist_orders_dataset o
JOIN olist_order_items_dataset oi ON o.order_id = oi.order_id
JOIN olist_customers_dataset c    ON o.customer_id = c.customer_id
JOIN (
  SELECT customer_unique_id, COUNT(*) AS order_count
  FROM olist_orders_dataset o2
  JOIN olist_customers_dataset c2 ON o2.customer_id = c2.customer_id
  GROUP BY customer_unique_id
) t ON c.customer_unique_id = t.customer_unique_id
WHERE o.order_status = 'delivered';

.print ''
.print '========================================'
.print 'Q2. 月度趋势：GMV、订单数、AOV'
.print '========================================'
SELECT
  strftime('%Y-%m', order_purchase_timestamp)                               AS month,
  COUNT(DISTINCT o.order_id)                                                AS orders,
  ROUND(SUM(oi.price + oi.freight_value), 2)                                AS gmv,
  ROUND(SUM(oi.price + oi.freight_value) / COUNT(DISTINCT o.order_id), 2)   AS aov,
  COUNT(DISTINCT c.customer_unique_id)                                      AS unique_buyers
FROM olist_orders_dataset o
JOIN olist_order_items_dataset oi ON o.order_id = oi.order_id
JOIN olist_customers_dataset c    ON o.customer_id = c.customer_id
WHERE o.order_status = 'delivered'
GROUP BY month
ORDER BY month;

.print ''
.print '========================================'
.print 'Q3. 支付方式分布'
.print '========================================'
SELECT
  payment_type,
  COUNT(*)                                                                  AS orders,
  ROUND(SUM(payment_value), 2)                                              AS gmv,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER(), 2)                         AS pct_orders
FROM olist_order_payments_dataset p
JOIN olist_orders_dataset o ON p.order_id = o.order_id
WHERE o.order_status = 'delivered'
GROUP BY payment_type
ORDER BY orders DESC;

.print ''
.print '========================================'
.print 'Q4. 客户下单次数分布（衡量复购深度）'
.print '========================================'
SELECT
  CASE
    WHEN order_count = 1 THEN '1 次（一次性）'
    WHEN order_count = 2 THEN '2 次'
    WHEN order_count >= 3 THEN '3+ 次'
  END                                                                AS bucket,
  COUNT(*)                                                           AS customers,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER(), 2)                  AS pct
FROM (
  SELECT c.customer_unique_id, COUNT(*) AS order_count
  FROM olist_orders_dataset o
  JOIN olist_customers_dataset c ON o.customer_id = c.customer_id
  GROUP BY c.customer_unique_id
)
GROUP BY bucket
ORDER BY customers DESC;

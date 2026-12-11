-- =====================================================================
-- 04 Cohort 留存矩阵
-- 按"首购月"分组，看这批用户在之后每个月的复购比例
-- 输出矩阵：行 = 首购月，列 = M+N 月留存率
-- =====================================================================

.print '========================================'
.print 'Q1. Cohort 留存矩阵（按月）'
.print '========================================'
WITH user_orders AS (
  SELECT
    c.customer_unique_id,
    strftime('%Y-%m', o.order_purchase_timestamp)  AS order_month
  FROM olist_orders_dataset o
  JOIN olist_customers_dataset c ON o.customer_id = c.customer_id
  WHERE o.order_status = 'delivered'
),
cohort AS (
  SELECT
    customer_unique_id,
    MIN(order_month)                                 AS cohort_month,
    -- cohort 的年和月（用窗口函数按人取最早那个）
    MIN(CAST(strftime('%Y', order_month) AS INTEGER)) OVER (PARTITION BY customer_unique_id) AS cohort_year,
    MIN(CAST(strftime('%m', order_month) AS INTEGER)) OVER (PARTITION BY customer_unique_id) AS cohort_mon,
    -- 当前订单的年和月
    order_month,
    CAST(strftime('%Y', order_month) AS INTEGER) AS order_year,
    CAST(strftime('%m', order_month) AS INTEGER) AS order_mon
  FROM user_orders
),
cohort_offset AS (
  SELECT
    customer_unique_id,
    cohort_month,
    -- 正确的月份差：(年差 × 12) + 月差，能正确处理跨年（如 2017-11 → 2018-01 = 2 个月）
    (order_year - cohort_year) * 12 + (order_mon - cohort_mon) AS months_offset
  FROM cohort
),
cohort_size AS (
  SELECT cohort_month, COUNT(DISTINCT customer_unique_id) AS cohort_users
  FROM cohort_offset
  GROUP BY cohort_month
),
retention AS (
  SELECT
    cohort_month,
    months_offset,
    COUNT(DISTINCT customer_unique_id) AS active_users
  FROM cohort_offset
  GROUP BY cohort_month, months_offset
)
SELECT
  r.cohort_month,
  cs.cohort_users,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 0 THEN r.active_users END)  / cs.cohort_users, 1)   AS M0,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 1 THEN r.active_users END)  / cs.cohort_users, 1)   AS M1,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 2 THEN r.active_users END)  / cs.cohort_users, 1)   AS M2,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 3 THEN r.active_users END)  / cs.cohort_users, 1)   AS M3,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 4 THEN r.active_users END)  / cs.cohort_users, 1)   AS M4,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 5 THEN r.active_users END)  / cs.cohort_users, 1)   AS M5,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset = 6 THEN r.active_users END)  / cs.cohort_users, 1)   AS M6,
  ROUND(100.0 * MAX(CASE WHEN r.months_offset >= 7 THEN r.active_users END) / cs.cohort_users, 1)   AS M7plus
FROM retention r
JOIN cohort_size cs ON r.cohort_month = cs.cohort_month
GROUP BY r.cohort_month, cs.cohort_users
ORDER BY r.cohort_month;

.print ''
.print '========================================'
.print 'Q2. 首购用户数月度增长（衡量获客节奏）'
.print '========================================'
WITH user_orders AS (
  SELECT
    c.customer_unique_id,
    MIN(strftime('%Y-%m', o.order_purchase_timestamp)) AS first_month
  FROM olist_orders_dataset o
  JOIN olist_customers_dataset c ON o.customer_id = c.customer_id
  WHERE o.order_status = 'delivered'
  GROUP BY c.customer_unique_id
)
SELECT first_month, COUNT(*) AS new_customers
FROM user_orders
GROUP BY first_month
ORDER BY first_month;

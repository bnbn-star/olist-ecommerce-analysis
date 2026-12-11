-- =====================================================================
-- 05 RFM 用户分层
-- R = Recency（距最近一次下单的天数，越小越好）
-- F = Frequency（下单次数，越多越好）
-- M = Monetary（总 GMV，越高越好）
-- 每个维度按 3 分位数打分 1-3，然后组合得分分层
-- =====================================================================

.print '========================================'
.print 'Q1. 每个用户的 RFM 指标'
.print '========================================'
WITH rfm_raw AS (
  SELECT
    c.customer_unique_id,
    -- Recency: 距最后一次下单的天数（以数据集中最晚订单日为基准）
    CAST((JULIANDAY((SELECT MAX(order_purchase_timestamp) FROM olist_orders_dataset)) -
          JULIANDAY(MAX(o.order_purchase_timestamp))) AS INTEGER) AS recency_days,
    -- Frequency: 独立下单次数（COUNT(DISTINCT o.order_id)，避免一个订单多件商品被重复计数）
    COUNT(DISTINCT o.order_id)                                    AS frequency,
    -- Monetary: 总 GMV
    ROUND(SUM(oi.price + oi.freight_value), 2)                    AS monetary
  FROM olist_orders_dataset o
  JOIN olist_customers_dataset     c  ON o.customer_id = c.customer_id
  JOIN olist_order_items_dataset  oi ON o.order_id = oi.order_id
  WHERE o.order_status = 'delivered'
  GROUP BY c.customer_unique_id
),
-- 用 3 分位数打分（1=最差, 3=最好）
-- ⚠️ Frequency 97% 都是 1，3 分位 qcut/OFFSET 会失效，必须手动分桶
rfm_scored AS (
  SELECT
    *,
    CASE
      WHEN recency_days <= (SELECT recency_days FROM rfm_raw ORDER BY recency_days ASC LIMIT 1 OFFSET (SELECT COUNT(*)/3 FROM rfm_raw)) THEN 3
      WHEN recency_days <= (SELECT recency_days FROM rfm_raw ORDER BY recency_days ASC LIMIT 1 OFFSET (SELECT 2*COUNT(*)/3 FROM rfm_raw)) THEN 2
      ELSE 1
    END AS R_score,
    -- ⚠️ Frequency 手动分桶（97% 都是 1，分位数法无效）
    CASE
      WHEN frequency >= 3 THEN 3
      WHEN frequency = 2  THEN 2
      ELSE 1
    END AS F_score,
    CASE
      WHEN monetary >= (SELECT monetary FROM rfm_raw ORDER BY monetary DESC LIMIT 1 OFFSET (SELECT COUNT(*)/3 FROM rfm_raw)) THEN 3
      WHEN monetary >= (SELECT monetary FROM rfm_raw ORDER BY monetary DESC LIMIT 1 OFFSET (SELECT 2*COUNT(*)/3 FROM rfm_raw)) THEN 2
      ELSE 1
    END AS M_score
  FROM rfm_raw
)
SELECT
  customer_unique_id,
  recency_days, frequency, monetary,
  R_score, F_score, M_score,
  R_score + F_score + M_score AS total_score,
  -- ⚠️ CASE WHEN 顺序很重要！先写最严格的条件，否则会被宽松条件"截胡"
  CASE
    WHEN R_score = 3 AND F_score = 3 AND M_score = 3 THEN '高价值客户 Champions'           -- 全维度满分
    WHEN R_score = 3 AND F_score <= 2                THEN '潜力客户 Potential'            -- 最近活跃但买得少 → 提前到 Loyal 之前
    WHEN R_score >= 2 AND F_score >= 2 AND M_score >= 2 THEN '忠诚客户 Loyal'               -- 各维度不差
    WHEN R_score = 1 AND F_score = 1 AND M_score = 1 THEN '沉睡客户 Hibernating'          -- 全 1 分 → 提前到 At Risk 之前
    WHEN R_score <= 2 AND F_score <= 2                THEN '流失风险 At Risk'             -- 低活跃 + 低频次
    ELSE '普通客户'                                                                        -- 其余归为普通
  END AS segment
FROM rfm_scored
ORDER BY total_score DESC
LIMIT 20;

.print ''
.print '========================================'
.print 'Q2. 各分层规模 + 价值贡献'
.print '========================================'
WITH rfm_raw AS (
  SELECT
    c.customer_unique_id,
    CAST((JULIANDAY((SELECT MAX(order_purchase_timestamp) FROM olist_orders_dataset)) -
          JULIANDAY(MAX(o.order_purchase_timestamp))) AS INTEGER) AS recency_days,
    COUNT(DISTINCT o.order_id)                                    AS frequency,
    ROUND(SUM(oi.price + oi.freight_value), 2)                    AS monetary
  FROM olist_orders_dataset o
  JOIN olist_customers_dataset     c  ON o.customer_id = c.customer_id
  JOIN olist_order_items_dataset  oi ON o.order_id = oi.order_id
  WHERE o.order_status = 'delivered'
  GROUP BY c.customer_unique_id
),
rfm_scored AS (
  SELECT
    *,
    CASE
      WHEN recency_days <= (SELECT recency_days FROM rfm_raw ORDER BY recency_days ASC LIMIT 1 OFFSET (SELECT COUNT(*)/3 FROM rfm_raw)) THEN 3
      WHEN recency_days <= (SELECT recency_days FROM rfm_raw ORDER BY recency_days ASC LIMIT 1 OFFSET (SELECT 2*COUNT(*)/3 FROM rfm_raw)) THEN 2
      ELSE 1
    END AS R_score,
    -- ⚠️ Frequency 手动分桶（97% 都是 1，分位数法无效）
    CASE
      WHEN frequency >= 3 THEN 3
      WHEN frequency = 2  THEN 2
      ELSE 1
    END AS F_score,
    CASE
      WHEN monetary >= (SELECT monetary FROM rfm_raw ORDER BY monetary DESC LIMIT 1 OFFSET (SELECT COUNT(*)/3 FROM rfm_raw)) THEN 3
      WHEN monetary >= (SELECT monetary FROM rfm_raw ORDER BY monetary DESC LIMIT 1 OFFSET (SELECT 2*COUNT(*)/3 FROM rfm_raw)) THEN 2
      ELSE 1
    END AS M_score
  FROM rfm_raw
),
seg AS (
  SELECT *,
  -- 与 Q1 保持一致的分层逻辑（顺序很重要！）
  CASE
    WHEN R_score = 3 AND F_score = 3 AND M_score = 3 THEN 'Champions'
    WHEN R_score = 3 AND F_score <= 2                THEN 'Potential'       -- 最近活跃但买得少
    WHEN R_score >= 2 AND F_score >= 2 AND M_score >= 2 THEN 'Loyal'
    WHEN R_score = 1 AND F_score = 1 AND M_score = 1 THEN 'Hibernating'      -- 提前到 At Risk 之前
    WHEN R_score <= 2 AND F_score <= 2                THEN 'At Risk'
    ELSE 'Normal'
  END AS segment
  FROM rfm_scored
)
SELECT
  segment,
  COUNT(*)                                                       AS customers,
  ROUND(SUM(monetary), 2)                                        AS gmv,
  ROUND(SUM(monetary) * 100.0 / (SELECT SUM(monetary) FROM seg), 1) AS gmv_share_pct,
  ROUND(AVG(monetary), 2)                                        AS avg_gmv_per_customer
FROM seg
GROUP BY segment
ORDER BY gmv DESC;

-- =====================================================================
-- 06 品类分析 + 关联购买
-- =====================================================================

.print '========================================'
.print 'Q1. 各品类 GMV 排名（TOP 20）'
.print '========================================'
SELECT
  p.product_category_name                                       AS category,
  COUNT(DISTINCT o.order_id)                                    AS orders,
  COUNT(DISTINCT oi.product_id)                                 AS sku_count,
  ROUND(SUM(oi.price + oi.freight_value), 2)                    AS gmv,
  ROUND(AVG(oi.price + oi.freight_value), 2)                    AS avg_item_value,
  ROUND(100.0 * SUM(oi.price + oi.freight_value) /
        (SELECT SUM(oi2.price + oi2.freight_value)
         FROM olist_order_items_dataset oi2
         JOIN olist_orders_dataset o2 ON oi2.order_id = o2.order_id
         WHERE o2.order_status = 'delivered'), 2)               AS gmv_share_pct
FROM olist_order_items_dataset oi
JOIN olist_orders_dataset  o ON oi.order_id   = o.order_id
JOIN olist_products_dataset p ON oi.product_id = p.product_id
WHERE o.order_status = 'delivered'
  AND p.product_category_name IS NOT NULL
GROUP BY category
ORDER BY gmv DESC
LIMIT 20;

.print ''
.print '========================================'
.print 'Q2. 品类头部集中度：前 N 品类占比'
.print '========================================'
WITH cat_gmv AS (
  SELECT
    p.product_category_name,
    SUM(oi.price + oi.freight_value) AS gmv,
    ROW_NUMBER() OVER (ORDER BY SUM(oi.price + oi.freight_value) DESC) AS rn
  FROM olist_order_items_dataset oi
  JOIN olist_orders_dataset  o ON oi.order_id   = o.order_id
  JOIN olist_products_dataset p ON oi.product_id = p.product_id
  WHERE o.order_status = 'delivered'
  GROUP BY p.product_category_name
)
SELECT
  rn                                          AS rank,
  product_category_name                       AS category,
  ROUND(gmv, 2)                               AS gmv,
  ROUND(100.0 * gmv / (SELECT SUM(gmv) FROM cat_gmv), 2) AS pct,
  ROUND(100.0 * SUM(gmv) OVER (ORDER BY rn) / (SELECT SUM(gmv) FROM cat_gmv), 2) AS cum_pct
FROM cat_gmv
WHERE rn <= 10;

.print ''
.print '========================================'
.print 'Q3. 关联购买：同一订单中最常一起出现的品类对'
.print '========================================'
WITH order_cats AS (
  SELECT DISTINCT
    oi.order_id,
    p.product_category_name AS category
  FROM olist_order_items_dataset oi
  JOIN olist_orders_dataset  o ON oi.order_id   = o.order_id
  JOIN olist_products_dataset p ON oi.product_id = p.product_id
  WHERE o.order_status = 'delivered'
    AND p.product_category_name IS NOT NULL
),
cat_pairs AS (
  SELECT
    LEAST(a.category, b.category)  AS cat_a,
    GREATEST(a.category, b.category) AS cat_b,
    COUNT(*)                        AS pair_count
  FROM order_cats a
  JOIN order_cats b ON a.order_id = b.order_id AND a.category < b.category
  GROUP BY cat_a, cat_b
)
SELECT cat_a, cat_b, pair_count
FROM cat_pairs
ORDER BY pair_count DESC
LIMIT 15;

.print ''
.print '========================================'
.print 'Q4. 评价 vs GMV：各品类评分 + 1星差评率'
.print '========================================'
SELECT
  p.product_category_name                                       AS category,
  ROUND(SUM(oi.price + oi.freight_value), 2)                    AS gmv,
  ROUND(AVG(CAST(r.review_score AS FLOAT)), 2)                  AS avg_review,
  ROUND(100.0 * SUM(CASE WHEN r.review_score = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS one_star_rate_pct,
  COUNT(*)                                                      AS reviews
FROM olist_order_items_dataset oi
JOIN olist_orders_dataset     o ON oi.order_id   = o.order_id
JOIN olist_products_dataset  p ON oi.product_id = p.product_id
JOIN olist_order_reviews_dataset r ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
  AND p.product_category_name IS NOT NULL
GROUP BY category
HAVING reviews >= 100
ORDER BY gmv DESC
LIMIT 20;

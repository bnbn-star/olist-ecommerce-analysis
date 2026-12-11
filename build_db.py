"""
将 Olist 原始 CSV 批量导入 SQLite，自动解析时间字段。
运行后生成 data/processed/olist.db，后续所有 SQL 分析均基于此库。
"""
import os
import glob
import sqlite3
import pandas as pd

ROOT = os.path.dirname(__file__)
RAW = os.path.join(ROOT, "data", "raw")
DB_PATH = os.path.join(ROOT, "data", "processed", "olist.db")

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

# 如果已存在，先删掉重建
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

conn = sqlite3.connect(DB_PATH)

# 时间列映射：表名 -> 需要解析为 datetime 的列
DATE_COLS = {
    "olist_orders_dataset": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "olist_order_items_dataset": ["shipping_limit_date"],
    "olist_order_payments_dataset": [],
    "olist_order_reviews_dataset": [
        "review_creation_date",
        "review_answer_timestamp",
    ],
    "olist_customers_dataset": [],
    "olist_geolocation_dataset": [],
    "olist_order_item_geolocation": [],
    "olist_products_dataset": [],
    "olist_sellers_dataset": [],
}

csv_files = sorted(glob.glob(os.path.join(RAW, "olist_*.csv")))
print(f"发现 {len(csv_files)} 个 CSV 文件\n")

for csv_path in csv_files:
    fname = os.path.basename(csv_path)
    # 去掉 _dataset 后缀让表名更干净，但保留完整名避免冲突
    table_name = fname.replace(".csv", "")

    print(f"导入 {table_name} ... ", end="", flush=True)

    df = pd.read_csv(csv_path, encoding="utf-8")

    # 解析时间列
    date_cols = DATE_COLS.get(table_name, [])
    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # 写入 SQLite
    df.to_sql(table_name, conn, if_exists="replace", index=False)

    # 打印行数
    count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    print(f"{count:,} 行 ✓")

# 建索引加速常用查询
INDEXES = [
    "CREATE INDEX idx_orders_customer ON olist_orders_dataset(customer_id)",
    "CREATE INDEX idx_orders_purchase ON olist_orders_dataset(order_purchase_timestamp)",
    "CREATE INDEX idx_orders_status ON olist_orders_dataset(order_status)",
    "CREATE INDEX idx_items_order ON olist_order_items_dataset(order_id)",
    "CREATE INDEX idx_items_product ON olist_order_items_dataset(product_id)",
    "CREATE INDEX idx_items_seller ON olist_order_items_dataset(seller_id)",
    "CREATE INDEX idx_payments_order ON olist_order_payments_dataset(order_id)",
    "CREATE INDEX idx_customers_unique ON olist_customers_dataset(customer_unique_id)",
    "CREATE INDEX idx_reviews_order ON olist_order_reviews_dataset(order_id)",
]
print("\n创建索引...")
for ddl in INDEXES:
    conn.execute(ddl)
print("完成 ✓")

conn.commit()

# 输出表概览
print("\n========== 数据库概览 ==========")
tables = conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
).fetchall()
for (t,) in tables:
    n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:50s} {n:>10,} 行")

conn.close()
print(f"\n数据库已保存: {DB_PATH}")

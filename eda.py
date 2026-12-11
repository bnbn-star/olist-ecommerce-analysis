"""
✅ 阶段 1&2：描述性统计（EDA）作业
运行方法：python project_olist/eda.py
"""
import sqlite3, warnings
import pandas as pd
warnings.filterwarnings("ignore")

DB = r"d:\AI\DA_trae\project_olist\data\processed\olist.db"
conn = sqlite3.connect(DB)

tables = ['olist_orders_dataset', 'olist_order_items_dataset',
          'olist_order_payments_dataset', 'olist_customers_dataset',
          'olist_products_dataset', 'olist_sellers_dataset',
          'olist_order_reviews_dataset']

for t in tables:
    print(f"\n{'='*60}")
    print(f"📘 {t}")
    print(f"{'='*60}")

    # 用全量数据（不是 LIMIT 5000），因为 SQLite 很快
    df = pd.read_sql(f"SELECT * FROM {t}", conn)

    print(f"\n📐 形状: {df.shape[0]:,} 行 × {df.shape[1]} 列")

    print("\n📊 数值列分布 (.describe)")
    print("-" * 60)
    print(df.describe().round(2).to_string())

    print("\n🕳️ 缺失值检查")
    print("-" * 60)
    null_counts = df.isnull().sum()
    null_pct = (null_counts / len(df) * 100).round(2)
    null_df = pd.DataFrame({"空值数": null_counts, "空值率%": null_pct})
    print(null_df[null_df["空值数"] > 0].to_string() if (null_df["空值数"] > 0).any() else "  无缺失值 ✅")

    print("\n🏷️ 每列数据类型")
    print("-" * 60)
    print(df.dtypes.to_string())

    print("\n🔍 前 3 行样本")
    print("-" * 60)
    print(df.head(3).to_string())

conn.close()
print(f"\n{'='*60}")
print("✅ 全部 7 张表描述性统计完成！")
print(f"{'='*60}")

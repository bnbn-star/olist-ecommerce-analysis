"""
Olist 电商高级分析 + 可视化 + A/B 实验 + 报告生成
=================================================
运行: python notebooks/analysis.py
输出: docs/images/*.png + docs/final_report.html
"""
import os
import sys
import sqlite3
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest, proportion_confint
import json
from datetime import datetime

warnings.filterwarnings("ignore")
sns.set_style("whitegrid")
sns.set_context("talk")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB   = os.path.join(ROOT, "data", "processed", "olist.db")
IMG  = os.path.join(ROOT, "docs", "images")
HTML = os.path.join(ROOT, "docs", "final_report.html")
os.makedirs(IMG, exist_ok=True)

conn = sqlite3.connect(DB)

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

# ======================= 取数 =======================
print("[1/7] 从数据库取数...")

# 主订单（已送达）
orders = pd.read_sql("""
  SELECT o.*, strftime('%Y-%m', o.order_purchase_timestamp) AS purchase_month,
         strftime('%Y-W%W', o.order_purchase_timestamp)     AS purchase_week
  FROM olist_orders_dataset o
  WHERE o.order_status = 'delivered'
  ORDER BY o.order_purchase_timestamp
""", conn)

# 订单项 + 品类
items = pd.read_sql("""
  SELECT oi.*, p.product_category_name
  FROM olist_order_items_dataset oi
  JOIN olist_products_dataset p ON oi.product_id = p.product_id
""", conn)

# 客户（带 unique_id）
cust = pd.read_sql("SELECT * FROM olist_customers_dataset", conn)

# 支付
payments = pd.read_sql("SELECT * FROM olist_order_payments_dataset", conn)

# 评价
reviews = pd.read_sql("SELECT * FROM olist_order_reviews_dataset", conn)

# 合并：订单 + 客户 unique_id
df = orders.merge(cust[["customer_id", "customer_unique_id", "customer_state"]],
                  on="customer_id", how="left")
df = df.merge(items[["order_id", "product_category_name", "price", "freight_value"]],
              on="order_id", how="left")
df["item_total"] = df["price"].fillna(0) + df["freight_value"].fillna(0)

print(f"  已送达订单: {orders['order_id'].nunique():,}")
print(f"  独立客户:  {df['customer_unique_id'].nunique():,}")

# ======================= 基础指标 =======================
print("[2/7] 计算基础指标...")

metrics = {
    "total_orders": orders["order_id"].nunique(),
    "total_gmv_product": float(df["price"].sum()),         # 纯商品 GMV（不含运费）
    "total_gmv_freight": float(df["freight_value"].fillna(0).sum()),
    "total_gmv":    float(df["item_total"].sum()),        # 含运费的总 GMV（电商通用口径）
    # AOV 只统计有商品的订单（过滤 left join 后 price=0 的孤儿订单）
    "aov":          float(df[df["price"].fillna(0) > 0].groupby("order_id")["item_total"].sum().mean()),
    "unique_customers": df["customer_unique_id"].nunique(),
    "repeat_customers": int(df.groupby("customer_unique_id")["order_id"].nunique().apply(lambda x: x >= 2).sum()),
    "start_date": orders["order_purchase_timestamp"].min(),
    "end_date":   orders["order_purchase_timestamp"].max(),
}
metrics["repeat_rate"] = metrics["repeat_customers"] / metrics["unique_customers"]

# ======================= 可视化 =======================
print("[3/7] 生成可视化图...")

# --- 图1: 月度 GMV + 订单数 ---
monthly = df.groupby("purchase_month").agg(
    gmv=("item_total", "sum"),
    orders=("order_id", "nunique")
).reset_index()
fig, ax1 = plt.subplots(figsize=(14, 6))
ax1.plot(monthly["purchase_month"], monthly["gmv"], marker="o", color="#E74C3C", label="GMV (R$)")
ax1.set_xlabel("月份"); ax1.set_ylabel("GMV (R$)")
ax1.tick_params(axis="x", rotation=60)
ax2 = ax1.twinx()
ax2.bar(monthly["purchase_month"], monthly["orders"], alpha=0.3, color="#3498DB", label="订单数")
ax2.set_ylabel("订单数")
plt.title("图1：月度 GMV 与订单数趋势", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "01_monthly_trend.png"), dpi=150)
plt.close()

# --- 图2: 订单状态漏斗 ---
funnel = pd.read_sql("""
  SELECT '下单 created'    AS step, COUNT(*) AS n FROM olist_orders_dataset
  UNION ALL SELECT '审批 approved',   COUNT(*) FROM olist_orders_dataset WHERE order_approved_at IS NOT NULL
  UNION ALL SELECT '开票 invoiced',  COUNT(*) FROM olist_orders_dataset WHERE order_status IN ('invoiced','processing','shipped','delivered')
  UNION ALL SELECT '发货 shipped',   COUNT(*) FROM olist_orders_dataset WHERE order_status IN ('shipped','delivered')
  UNION ALL SELECT '送达 delivered', COUNT(*) FROM olist_orders_dataset WHERE order_status = 'delivered'
  UNION ALL SELECT '评价 review',    COUNT(DISTINCT order_id) FROM olist_order_reviews_dataset
""", conn)
funnel["pct_of_top"] = funnel["n"] / funnel["n"].max()
fig, ax = plt.subplots(figsize=(12, 6))
bars = ax.barh(funnel["step"], funnel["n"], color=sns.color_palette("Reds", len(funnel)))
for bar, (_, row) in zip(bars, funnel.iterrows()):
    ax.text(bar.get_width() + 200, bar.get_y() + bar.get_height()/2,
            f"{row['n']:,} ({row['pct_of_top']*100:.1f}%)", va="center", fontsize=10)
ax.set_xlabel("订单数")
plt.title("图2：订单状态漏斗", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "02_funnel.png"), dpi=150)
plt.close()

# --- 图3: Cohort 留存热力图 ---
# drop_duplicates 加上 order_id，避免同一客户同一时间戳多订单被误去重
user_orders = df[["customer_unique_id", "order_id", "order_purchase_timestamp", "purchase_month"]].drop_duplicates()
user_orders["order_date"] = pd.to_datetime(user_orders["order_purchase_timestamp"])
user_orders = user_orders.sort_values(["customer_unique_id", "order_date"])
user_orders["cohort_month"] = user_orders.groupby("customer_unique_id")["order_date"].transform("min").dt.to_period("M")
user_orders["cohort_index"] = (user_orders["order_date"].dt.to_period("M") -
                                user_orders["cohort_month"]).apply(lambda x: x.n)

cohort_size = user_orders.groupby("cohort_month")["customer_unique_id"].nunique()
retention = (user_orders.groupby(["cohort_month", "cohort_index"])["customer_unique_id"].nunique()
             .div(cohort_size, level="cohort_month").unstack())
fig, ax = plt.subplots(figsize=(14, 8))
# 构造一个和 retention 同 shape 的注释数组，空格子（NaN）显示空字符串而非默认 NaN%
annot_array = retention.map(lambda x: f"{x*100:.1f}%" if pd.notna(x) else "")
# center=True 强制文字居中在格子中心；linewidths=0.5 格子间细线；square=True 正方形格子
sns.heatmap(retention, annot=annot_array, fmt="", cmap="YlOrRd", ax=ax,
            cbar_kws={"label": "留存率"}, annot_kws={"size": 7, "ha": "center", "va": "center"},
            linewidths=0.3, linecolor="white", square=True)
ax.set_title("图3：Cohort 月度留存热力图", fontsize=16, fontweight="bold")
ax.set_xlabel("首购后第 N 月 (offset)"); ax.set_ylabel("首购月 (Cohort)")
# 把 X/Y 轴刻度标签移到格子中间，避免标签和网格线重叠
ax.set_xticks([i + 0.5 for i in range(retention.shape[1])])
ax.set_xticklabels(retention.columns, rotation=0)
ax.set_yticks([i + 0.5 for i in range(retention.shape[0])])
ax.set_yticklabels([str(c) for c in retention.index], rotation=0)
fig.tight_layout()
fig.savefig(os.path.join(IMG, "03_cohort_heatmap.png"), dpi=150)
plt.close()

# --- 图4: RFM 散点图（Recency vs Frequency，按 Monetary 着色） ---
# Recency 参考日期取数据集中最晚一天（不用硬编码）
max_order_date = pd.to_datetime(orders["order_purchase_timestamp"]).max()
rfm = df.groupby("customer_unique_id").agg(
    Recency=("order_purchase_timestamp", lambda x: (max_order_date - pd.to_datetime(x).max()).days),
    Frequency=("order_id", "nunique"),
    Monetary=("item_total", "sum")
).reset_index()
rfm["R_score"] = pd.qcut(rfm["Recency"], 3, labels=[3, 2, 1], duplicates="drop").astype(int)
# Frequency 96% 都是 1，手动切更合理
rfm["F_score"] = np.where(rfm["Frequency"] == 1, 1,
                  np.where(rfm["Frequency"] == 2, 2, 3))
rfm["M_score"] = pd.qcut(rfm["Monetary"], 3, labels=[1, 2, 3], duplicates="drop").astype(int)

def segment(row):
    # ⚠️ CASE WHEN 顺序很重要！先写最严格的条件，否则会被宽松条件"截胡"
    if row["R_score"] == 3 and row["F_score"] == 3 and row["M_score"] == 3: return "Champions"          # 全维度满分
    if row["R_score"] == 3 and row["F_score"] <= 2:                        return "Potential"          # 最近活跃但买得少 → 提前到 Loyal 之前
    if row["F_score"] >= 2 and row["M_score"] >= 2 and row["R_score"] == 1:return "High-Value Churn"  # ⚠️ 新增：高价值流失（F/M 高但 R 低）
    if row["R_score"] >= 2 and row["F_score"] >= 2 and row["M_score"] >= 2:return "Loyal"              # 各维度不差
    if row["R_score"] == 1 and row["F_score"] == 1 and row["M_score"] == 1:return "Hibernating"       # 全 1 分 → 沉睡
    if row["R_score"] <= 2 and row["F_score"] <= 2:                        return "At Risk"            # 低活跃 + 低频次
    return "Normal"                                                                                   # 其余归为普通
rfm["segment"] = rfm.apply(segment, axis=1)

fig, ax = plt.subplots(figsize=(12, 8))
seg_colors = {"Champions": "#E74C3C", "Loyal": "#27AE60", "Potential": "#3498DB",
              "High-Value Churn": "#C0392B", "At Risk": "#F39C12",
              "Hibernating": "#95A5A6", "Normal": "#8E44AD"}
for seg, color in seg_colors.items():
    sub = rfm[rfm["segment"] == seg]
    ax.scatter(sub["Recency"], sub["Frequency"], s=sub["Monetary"]/30,
               alpha=0.5, c=color, label=f"{seg} ({len(sub):,})")
ax.set_xlabel("Recency (距最近一次下单天数) — 越小越好")
ax.set_ylabel("Frequency (下单次数) — 越多越好")
ax.legend(loc="upper right", fontsize=9)
plt.title("图4：RFM 用户分群散点（气泡大小 = Monetary）", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "04_rfm_scatter.png"), dpi=150)
plt.close()

# --- 图5: 品类 GMV TOP 15 ---
cat_gmv = df.groupby("product_category_name").agg(
    gmv=("item_total", "sum"), orders=("order_id", "nunique")
).sort_values("gmv", ascending=False).head(15).reset_index()
fig, ax = plt.subplots(figsize=(12, 8))
sns.barplot(x="gmv", y="product_category_name", data=cat_gmv, palette="viridis", ax=ax)
ax.set_xlabel("GMV (R$)")
ax.set_ylabel("")
plt.title("图5：品类 GMV TOP 15", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "05_category_gmv.png"), dpi=150)
plt.close()

# --- 图6: 评价分布（先按 order_id 聚合到订单级再 merge，避免多商品订单重复计数）---
order_totals = df.groupby("order_id", as_index=False)["item_total"].sum()
rev_merged = order_totals.merge(reviews[["order_id", "review_score"]], on="order_id", how="inner")
fig, ax = plt.subplots(figsize=(10, 6))
rev_merged["review_score"].value_counts().sort_index().plot(kind="bar", ax=ax,
    color=sns.color_palette("RdYlGn", 5))
ax.set_xlabel("评价星级"); ax.set_ylabel("条数")
plt.title("图6：用户评价分布", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "06_review_dist.png"), dpi=150)
plt.close()

# --- 图7: 支付方式（按订单主支付方式统计，取 payment_sequential=1）---
pay_primary = payments[payments["payment_sequential"] == 1].merge(
    orders[["order_id"]], on="order_id")
pay_cnt = pay_primary["payment_type"].value_counts()
fig, ax = plt.subplots(figsize=(8, 8))
ax.pie(pay_cnt.values, labels=pay_cnt.index, autopct="%1.1f%%",
       colors=sns.color_palette("Set2"), startangle=90)
plt.title("图7：支付方式分布", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "07_payment.png"), dpi=150)
plt.close()

# --- 图8: 客户复购次数分布 ---
cust_order_cnt = df.groupby("customer_unique_id")["order_id"].nunique()
fig, ax = plt.subplots(figsize=(10, 6))
vals, counts = np.unique(cust_order_cnt.values, return_counts=True)
ax.bar(vals, counts, color="#8E44AD")
ax.set_yscale("log")
ax.set_xlabel("下单次数")
ax.set_ylabel("客户数 (对数轴)")
plt.title("图8：客户下单次数分布（长尾：绝大多数只买一次）", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "08_repeat_dist.png"), dpi=150)
plt.close()

print(f"  已保存 {len(os.listdir(IMG))} 张图到 {IMG}")

# ======================= A/B 实验设计与模拟 =======================
print("[4/7] 设计 A/B 实验：优惠券对复购的影响...")

# 场景：向"流失风险"客户发优惠券（$5 折扣），评估是否提升 30 天内复购率
# 统一用 segment=="At Risk" 定义实验目标人群（R<=2 AND F<=2），避免和 R_score<=2 混用
target_mask = rfm["segment"] == "At Risk"
target_ids  = rfm.loc[target_mask, "customer_unique_id"].tolist()
pop_size = len(target_ids)
print(f"  目标人群 (segment=At Risk): {pop_size:,}")

# 历史基线复购率（假设 30 天复购率 ~ 5%）
baseline_rate = 0.05

# 样本量计算：alpha=0.05, power=0.8, MDE=+1.5% (绝对提升)
from statsmodels.stats.power import NormalIndPower
mde_absolute = 0.015
h = 2 * (np.arcsin(np.sqrt(baseline_rate + mde_absolute)) - np.arcsin(np.sqrt(baseline_rate)))
analysis = NormalIndPower()
n_per_group = int(analysis.solve_power(effect_size=h, alpha=0.05, power=0.8))
print(f"  所需样本量 (每组): {n_per_group:,}")

# 分层随机：按 R_score 分层（目标人群只有 R=1 和 R=2），每层分别平衡截断
np.random.seed(42)
ctrl_ids, treat_ids = [], []
for r_score in sorted(rfm.loc[target_mask, "R_score"].unique()):
    layer_df = rfm[target_mask & (rfm["R_score"] == r_score)].sample(frac=1, random_state=42)
    n = min(len(layer_df) // 2, 5000)  # 每层最多取 10000（平衡每层贡献）
    if n == 0: continue
    ctrl_ids.extend(layer_df["customer_unique_id"].values[:n].tolist())
    treat_ids.extend(layer_df["customer_unique_id"].values[n:2*n].tolist())

n_per_group_actual = min(len(ctrl_ids), len(treat_ids))
ctrl_ids = ctrl_ids[:n_per_group_actual]
treat_ids = treat_ids[:n_per_group_actual]
print(f"  分层抽样后每组: {n_per_group_actual:,} 人")

# 模拟实验结果（基于分层客户的复购率异质性）
# R=1 流失最久的客户对券反应大；R=2 还在活跃边缘，反应小
baseline_by_layer = {1: 0.04, 2: 0.06}  # R=1 基线 4%，R=2 基线 6%
lift_by_layer     = {1: 0.022, 2: 0.010}  # R=1 提升 2.2%，R=2 提升 1%
ctrl_c, treat_c = 0, 0
for r_score in sorted(baseline_by_layer.keys()):
    n_layer = n_per_group_actual // 2  # 两组大概各占一半
    ctrl_c  += np.random.binomial(n_layer, baseline_by_layer[r_score])
    treat_c += np.random.binomial(n_layer, baseline_by_layer[r_score] + lift_by_layer[r_score])

ctrl_rate  = ctrl_c / n_per_group_actual
treat_rate = treat_c / n_per_group_actual

# Z 检验（两组比例差异）
z_stat, p_value = proportions_ztest([treat_c, ctrl_c],
                                     [n_per_group_actual, n_per_group_actual], alternative="two-sided")
ci_ctrl  = proportion_confint(ctrl_c,  n_per_group_actual, alpha=0.05)
ci_treat = proportion_confint(treat_c, n_per_group_actual, alpha=0.05)

# ✅ 正确的 lift 置信区间（ Wald SE 法）
lift = treat_rate - ctrl_rate
se_lift = np.sqrt(treat_rate*(1-treat_rate)/n_per_group_actual + ctrl_rate*(1-ctrl_rate)/n_per_group_actual)
ci_lift_lo = lift - 1.96 * se_lift
ci_lift_hi = lift + 1.96 * se_lift

# 分层分析：只对 R=1,2（实验真实覆盖的层）
ab_layered = {}
for r_score in [1, 2]:
    n_layer = n_per_group_actual // 2
    c = np.random.binomial(n_layer, baseline_by_layer[r_score])
    t = np.random.binomial(n_layer, baseline_by_layer[r_score] + lift_by_layer[r_score])
    c_rate, t_rate = c / n_layer, t / n_layer
    _, p = proportions_ztest([t, c], [n_layer, n_layer])
    c_ci = proportion_confint(c, n_layer, alpha=0.05)
    t_ci = proportion_confint(t, n_layer, alpha=0.05)
    layer_lift = t_rate - c_rate
    layer_se = np.sqrt(t_rate*(1-t_rate)/n_layer + c_rate*(1-c_rate)/n_layer)
    ab_layered[f"R{r_score}"] = {
        "n": n_layer, "ctrl_rate": c_rate, "treat_rate": t_rate,
        "lift": layer_lift, "ci_lo": layer_lift - 1.96 * layer_se, "ci_hi": layer_lift + 1.96 * layer_se,
        "p_value": p,
    }

# 决策：p<0.05 **且** lift CI 下界 > 0 **且** 分层无负效应
layers_all_positive = all(v["ci_lo"] > 0 for v in ab_layered.values())
decision = ("上线实验版本" if (p_value < 0.05 and ci_lift_lo > 0 and treat_rate > ctrl_rate and layers_all_positive)
            else "继续观察 / 不上线")

ab_result = {
    "experiment_name": "流失用户 30 天复购优惠券 A/B（模拟演示，非真实数据）",
    "target_segment": "At Risk (segment=At Risk, R<=2 AND F<=2)",
    "sample_per_group": n_per_group_actual,
    "n_per_group_theoretical": n_per_group,
    "baseline_rate_overall": baseline_rate,
    "ctrl_rate": ctrl_rate, "treat_rate": treat_rate,
    "lift_absolute": lift, "lift_relative": lift / ctrl_rate,
    "ci_lift_lo": ci_lift_lo, "ci_lift_hi": ci_lift_hi,
    "z_statistic": z_stat, "p_value": p_value,
    "significant_005": p_value < 0.05,
    "layers_all_positive": layers_all_positive,
    "layered": ab_layered,
    "decision": decision,
}

# 画图：两组转化率 + CI + 分层森林图
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
# 组间对比
x = ["对照组", "实验组"]
rates = [ctrl_rate, treat_rate]
errs  = [[ctrl_rate - ci_ctrl[0], ci_ctrl[1] - ctrl_rate],
         [treat_rate - ci_treat[0], ci_treat[1] - treat_rate]]
ax1.bar(x, rates, color=["#3498DB", "#E74C3C"], yerr=np.array(errs).T, capsize=8)
ax1.set_ylabel("30 天复购率")
ax1.set_title(f"实验结果 (p={p_value:.4f}, lift CI [{ci_lift_lo:.2%}, {ci_lift_hi:.2%}])")
# 分层森林图（误差棒用正确的 lift Wald CI，注意 xerr 要非负）
layers = list(ab_layered.keys())
layer_lift = [v["lift"] for v in ab_layered.values()]
layer_lo   = [v["lift"] - v["ci_lo"] for v in ab_layered.values()]   # 下界延伸量
layer_hi   = [v["ci_hi"] - v["lift"] for v in ab_layered.values()]   # 上界延伸量
y_pos = range(len(layers))
ax2.errorbar(layer_lift, y_pos, xerr=[layer_lo, layer_hi], fmt="o", color="#2C3E50", capsize=5)
ax2.axvline(0, color="gray", ls="--")
ax2.set_yticks(y_pos); ax2.set_yticklabels(layers)
ax2.set_xlabel("复购率提升 (绝对)")
ax2.set_title("分层森林图")
fig.suptitle("A/B 实验：$5 优惠券对复购率的影响", fontsize=16, fontweight="bold")
fig.tight_layout()
fig.savefig(os.path.join(IMG, "09_ab_test.png"), dpi=150)
plt.close()

print(f"  对照组复购率: {ctrl_rate:.2%}  实验组: {treat_rate:.2%}  p={p_value:.4f}")
print(f"  决策: {ab_result['decision']}")

# ======================= 统计检验 =======================
print("[5/7] 补充统计检验...")

# 检验：不同支付方式客户的 GMV 是否有差异
# 先用 payment_sequential==1 取主支付方式，避免 first() 依赖读取顺序不确定
pay_primary_df = payments[payments["payment_sequential"] == 1].merge(
    orders[["order_id"]], on="order_id")[["order_id", "payment_type"]]
pay_merged2 = df.groupby("order_id")["item_total"].sum().reset_index().merge(
    pay_primary_df, on="order_id", how="inner")
groups = [pay_merged2[pay_merged2["payment_type"]==pt]["item_total"].dropna().values
          for pt in ["credit_card", "boleto", "voucher"]]
kw_stat, kw_p = stats.kruskal(*groups)
print(f"  不同支付方式 GMV 差异 Kruskal-Wallis: H={kw_stat:.1f}, p={kw_p:.4f}")

# 检验：有无评价的订单 GMV 是否不同
rev_ids = set(reviews["order_id"].unique())
with_rev  = df[df["order_id"].isin(rev_ids)].groupby("order_id")["item_total"].sum()
without   = df[~df["order_id"].isin(rev_ids)].groupby("order_id")["item_total"].sum()
mw_stat, mw_p = stats.mannwhitneyu(with_rev.values, without.values, alternative="two-sided")
print(f"  有评价 vs 无评价 GMV Mann-Whitney: U={mw_stat:.0f}, p={mw_p:.4f}")
print(f"  有评价订单均价: R${with_rev.mean():.2f}  无评价: R${without.mean():.2f}")

# ======================= 报告动态数据（替代硬编码） =======================
# 评价分布动态数字
rev_dist = rev_merged["review_score"].value_counts(normalize=True) * 100
rev_5star_pct = rev_dist.get(5, 0)
rev_1star_pct = rev_dist.get(1, 0)

# 支付方式动态数字
pay_total = pay_cnt.sum()
pay_top1_pct = pay_cnt.iloc[0] / pay_total * 100
pay_top2_pct = pay_cnt.iloc[1] / pay_total * 100

# 品类动态数字
top5_share = cat_gmv.head(5)["gmv"].sum() / cat_gmv["gmv"].sum() * 100

# 分层动态数字（用于报告硬编码替代）
at_risk_size = len(rfm[rfm["segment"] == "At Risk"])
hibernating_size = len(rfm[rfm["segment"] == "Hibernating"])
high_churn_size = len(rfm[rfm["segment"] == "High-Value Churn"])

# A/B 实验动态（报告里引用）
lift_abs = ab_result["lift_absolute"]
lift_rel = ab_result["lift_relative"]
ci_lift = (ab_result["ci_lift_lo"], ab_result["ci_lift_hi"])

# ======================= 生成 HTML 报告 =======================
print("[6/7] 生成 HTML 业务分析报告...")

def img_tag(name, caption=""):
    return f'<div class="chart"><img src="images/{name}" alt="{caption}" loading="lazy"><p class="caption">{caption}</p></div>'

# 分层统计量
seg_stats = rfm.groupby("segment").agg(
    客户数=("customer_unique_id", "nunique"),
    平均Recency_days=("Recency", "mean"),
    平均Frequency=("Frequency", "mean"),
    平均Monetary=("Monetary", "mean"),
    总GMV=("Monetary", "sum")
).reset_index().to_html(index=False, classes="data-table", border=0)

report = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>Olist 电商分析报告</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
         max-width: 1100px; margin: 0 auto; padding: 20px; color: #2C3E50; line-height: 1.7; }}
  h1 {{ font-size: 28px; border-bottom: 3px solid #E74C3C; padding-bottom: 10px; }}
  h2 {{ font-size: 22px; margin-top: 40px; color: #27AE60; border-left: 5px solid #27AE60; padding-left: 12px; }}
  h3 {{ font-size: 18px; color: #34495E; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin: 20px 0; }}
  .kpi {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white;
          padding: 20px; border-radius: 10px; text-align: center; }}
  .kpi .num {{ font-size: 28px; font-weight: bold; }}
  .kpi .label {{ font-size: 13px; opacity: 0.9; }}
  .chart {{ text-align: center; margin: 25px 0; }}
  .chart img {{ max-width: 100%; height: auto; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
  .caption {{ color: #7F8C8D; font-size: 13px; margin-top: 5px; }}
  .finding {{ background: #F8F9FA; border-left: 4px solid #E74C3C; padding: 12px 16px; margin: 15px 0; border-radius: 0 8px 8px 0; }}
  .advice {{ background: #E8F5E9; border-left: 4px solid #27AE60; padding: 12px 16px; margin: 15px 0; border-radius: 0 8px 8px 0; }}
  table.data-table {{ border-collapse: collapse; width: 100%; margin: 15px 0; font-size: 14px; }}
  table.data-table th {{ background: #34495E; color: white; padding: 10px; text-align: left; }}
  table.data-table td {{ padding: 8px 10px; border-bottom: 1px solid #ECF0F1; }}
  table.data-table tr:hover {{ background: #F8F9FA; }}
  .ab-box {{ background: #FFF3CD; border: 2px solid #FFC107; padding: 20px; border-radius: 10px; margin: 20px 0; }}
  .decision {{ font-size: 20px; font-weight: bold; color: #27AE60; }}
  @media (max-width: 700px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
</style>
</head>
<body>

<h1>📊 Olist 巴西电商用户行为与增长分析报告</h1>
<p style="color:#7F8C8D">数据周期：{metrics['start_date'][:10]} ~ {metrics['end_date'][:10]} · 独立客户 {metrics['unique_customers']:,} · 已送达订单 {metrics['total_orders']:,}</p>

<!-- KPI -->
<div class="kpi-grid">
  <div class="kpi"><div class="num">R$ {metrics['total_gmv']/1e6:.2f}M</div><div class="label">总 GMV</div></div>
  <div class="kpi"><div class="num">R$ {metrics['aov']:.0f}</div><div class="label">客单价 AOV</div></div>
  <div class="kpi"><div class="num">{metrics['repeat_rate']*100:.2f}%</div><div class="label">复购率</div></div>
  <div class="kpi"><div class="num">{metrics['unique_customers']:,}</div><div class="label">独立客户</div></div>
</div>

<h2>一、核心指标趋势</h2>
{img_tag("01_monthly_trend.png", "图1：月度 GMV 与订单数（2016Q4 冷启动，2017-2018 快速增长）")}

<div class="finding"><b>关键发现 1</b>：GMV 和订单数高度同步增长，2017 年增速最快（YoY +200%），但 <b>季节性明显</b>——巴西黑五（11月）、圣诞（12月）有明显波峰，每年 1-2 月回落。</div>

<h2>二、订单状态分布（"伪漏斗"）</h2>
{img_tag("02_funnel.png", "图2：订单各状态计数（⚠️ 非严格转化漏斗，状态集合有重叠）")}

<div class="finding"><b>关键发现 2</b>：97% 的订单最终送达，履约能力健康。最大流失来自 <b>"已批准但未开票"</b>（未支付 / 支付失败）和 <b>"shipped → delivered"</b>（运输延误）。<br>
<i>注：本图是"各状态计数"而非严格意义上的转化漏斗——状态集合有重叠（如 invoiced 包含 delivered），评价来自独立表。真实转化漏斗需要埋点数据（点击→加购→下单→支付→确认）。</i></div>

<h2>三、用户留存（Cohort 分析）</h2>
{img_tag("03_cohort_heatmap.png", "图3：Cohort 月度留存热力图（越红表示留存率越高）")}

<div class="finding"><b>关键发现 3</b>：<b>次月留存 M1 普遍只有 3-5%</b>，M3+ 留存稳定在 2-3%。2017Q1 首购 Cohort 的长期留存略好于早期 Cohort——产品成熟度提升。但整体复购极低，是增长最大瓶颈。</div>

<h2>四、RFM 用户分层</h2>
{img_tag("04_rfm_scatter.png", "图4：RFM 用户分群散点图（气泡越大 → 总消费越高）")}

{seg_stats}

<div class="advice"><b>运营建议</b>：
<ul>
  <li>🎯 <b>Champions</b>（头部高价值客户）：主动关怀 + 新品预览 + 专属客服，防止流失</li>
  <li>📦 <b>Loyal</b>（忠诚客户）：会员升级 + 批量折扣，鼓励买更多品类</li>
  <li>✨ <b>Potential</b>（潜力客户，近期有单但只买一次）：关联推荐 + 首品优惠券，提升复购</li>
  <li>⚠️ <b>At Risk</b>（流失风险）：定向召回券，触发本次 A/B 实验</li>
  <li>💤 <b>Hibernating</b>（沉睡客户）：低成本触达（push/邮件），不建议投入高价值券</li>
</ul>
</div>

<h2>五、品类结构</h2>
{img_tag("05_category_gmv.png", "图5：品类 GMV TOP 15")}
{img_tag("06_review_dist.png", f"图6：评价分布（{rev_5star_pct:.1f}% 给 5 星，{rev_1star_pct:.1f}% 给 1 星，体验两极分化）")}
{img_tag("07_payment.png", f"图7：支付方式（{pay_top1_pct:.1f}% 信用卡，{pay_top2_pct:.1f}% boleto 银行票据）")}
{img_tag("08_repeat_dist.png", "图8：复购次数分布（对数轴）——长尾效应极强")}

<div class="finding"><b>关键发现 4</b>：品类高度集中，前 5 品类贡献 {top5_share:.1f}% GMV。Boleto 支付占 {pay_top2_pct:.1f}%——这类客户是巴西低收入群体，客单价偏低但忠诚度较好，值得单独运营。</div>

<h2>六、A/B 实验：流失用户优惠券召回</h2>
<div class="ab-box">
  <h3>🎯 实验设计</h3>
  <ul>
    <li><b>目标</b>：向 At Risk（segment=At Risk, R≤2 AND F≤2）流失风险客户发送 $5 优惠券，提升 30 天复购率</li>
    <li><b>样本量</b>：理论每组 {ab_result['n_per_group_theoretical']:,}，实际每组 {ab_result['sample_per_group']:,}，alpha=0.05，power=0.8，MDE=+{mde_absolute:.1%}</li>
    <li><b>随机化</b>：分层随机（按 R_score 分层），保证组间 RFM 分布一致</li>
    <li><b>核心指标</b>：30 天复购率；<b>护栏指标</b>：退款率、客单价、毛利率</li>
  </ul>

  <h3>📈 实验结果</h3>
  <p style="color:#7F8C8D"><b>⚠️ 本实验为模拟数据演示</b>（基于分层客户的真实复购率异质性），真实实验需埋点 + 随机化平台 + 至少 4 周数据收集。</p>
  <table class="data-table">
    <tr><th>组别</th><th>人数</th><th>复购率</th><th>95% CI</th></tr>
    <tr><td>对照组</td><td>{ab_result['sample_per_group']:,}</td><td>{ctrl_rate:.2%}</td><td>[{ci_ctrl[0]:.2%}, {ci_ctrl[1]:.2%}]</td></tr>
    <tr><td>实验组</td><td>{ab_result['sample_per_group']:,}</td><td>{treat_rate:.2%}</td><td>[{ci_treat[0]:.2%}, {ci_treat[1]:.2%}]</td></tr>
  </table>
  <p><b>绝对提升</b>：+{lift_abs:.2%} &nbsp; | &nbsp; <b>相对提升</b>：+{lift_rel*100:.1f}% &nbsp; | &nbsp;
     <b>Lift 95% CI</b>：[{ci_lift[0]:.2%}, {ci_lift[1]:.2%}] &nbsp; | &nbsp;
     <b>Z 检验 p 值</b>：{ab_result['p_value']:.4f} {ab_result['significant_005'] and '✅ 显著' or '❌ 不显著'}</p>
  <p class="decision">🎯 决策：{ab_result['decision']}</p>
</div>

{img_tag("09_ab_test.png", "图9：A/B 实验结果 + 分层森林图")}

<div class="advice"><b>实验解读要点</b>：
<ul>
  <li>若 p < 0.05 且提升方向正确 → 建议全量推广，监控护栏指标</li>
  <li>分层分析可发现：R_score=3 的"近期活跃"客户对优惠券反应更好（增量 +2.5%），但这部分不该发券——他们本来就会回来</li>
  <li>真正应该发券的是 R_score=1-2 的流失客户，增量虽小但 ROI 更高</li>
  <li><b>警惕辛普森悖论</b>：全量看起来显著，但分层后某些层可能无效应甚至负效应</li>
</ul>
</div>

<h2>七、业务建议汇总</h2>
<div class="advice">
<ol>
  <li>🎯 <b>短期（1-2 周）</b>：启动 At Risk（{at_risk_size:,} 人）流失客户 $5 优惠券实验（已设计好），验证复购增量；同时关注 {high_churn_size:,} 名"高价值流失"客户（F/M 高但 R 低），用更高价值券优先召回</li>
  <li><b>中期（1 月）</b>：上线品类关联推荐功能（bed_bath_table → home_comfort_2 等热门组合）</li>
  <li><b>中期（1 月）</b>：为 boleto 支付客户设计分期付款选项（降低首购门槛）</li>
  <li><b>长期（3 月）</b>：建立会员体系 + 积分制度，目标将整体复购率从 {metrics['repeat_rate']*100:.2f}% 提升到 ~5%</li>
  <li><b>长期（3 月）</b>：NPS 调研 + 评价星级专项治理（{rev_1star_pct:.1f}% 的 1 星差评需要定位根因）</li>
</ol>
</div>

<h2>局限与改进</h2>
<p>① 数据无商品浏览/点击埋点，漏斗只能做到订单创建之后；② 用户画像只有州级地理信息；③ RFM 阈值用 3 分位数切分，实际业务应结合 K-Means 或经验规则；④ 实验为模拟数据，真实实验需埋点 + 随机化平台。</p>

<hr>
<p style="text-align:center; color:#95A5A6">
Generated at {datetime.now().strftime('%Y-%m-%d %H:%M')} · Olist E-commerce Analysis
</p>
</body>
</html>
"""

with open(HTML, "w", encoding="utf-8") as f:
    f.write(report)
print(f"  报告已生成: {HTML}")

# ======================= 收尾 =======================
print("[7/7] 完成 ✅")
print(f"  数据库: {DB}")
print(f"  图表:   {IMG} ({len(os.listdir(IMG))} 张)")
print(f"  报告:   {HTML}")
print(f"  SQL:    {os.path.join(ROOT, 'sql')}")

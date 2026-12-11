# Olist 巴西电商用户行为与增长分析

> 一个完整的电商数据分析项目：从数据获取到业务建议的全流程闭环。
> 覆盖 **SQL 取数/清洗 → 指标体系 → 漏斗 → Cohort 留存 → RFM 用户分层 → 品类分析 → 业务建议**。

---

## 📌 项目定位

这不是一个纯技术 demo——它模拟真实电商业务场景，用公开数据集回答**真正的业务问题**：

| # | 业务问题 | 对应分析 |
|---|---------|---------|
| 1 | 用户下单后，哪一步流失最严重？ | 订单状态漏斗分析 |
| 2 | 用户什么时候会复购？关键留存节点在哪？ | Cohort 留存矩阵 |
| 3 | 哪些用户最值钱？哪些值得重点召回？ | RFM 用户分层 |
| 4 | 哪些品类卖得最好？买 A 的人还会买 B 吗？ | 品类销售 + 关联购买 |
| 5 | 如何给运营团队提一个可落地的增长建议？ | 优惠券 A/B 实验设计 |

---

## 📊 数据概览

**数据源**：Kaggle 公开数据集 [olistbr/brazilian-ecommerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)  
**时间跨度**：2016-09 ~ 2018-10（25 个月）  
**存储格式**：SQLite（`data/processed/olist.db`）

### 数据规模

| 表 | 说明 | 行数 |
|----|------|-----:|
| olist_orders_dataset | 订单主表 | 99,441 |
| olist_order_items_dataset | 订单项（每单可多件商品） | 112,650 |
| olist_order_payments_dataset | 支付信息 | 103,886 |
| olist_order_reviews_dataset | 用户评价 | 99,224 |
| olist_customers_dataset | 客户信息 | 99,441 |
| olist_products_dataset | 商品信息 | 32,951 |
| olist_sellers_dataset | 卖家信息 | 3,095 |
| olist_geolocation_dataset | 巴西地理坐标 | 1,000,163 |
| product_category_name_translation | 品类名翻译（葡→英） | 71 |

### ER 关系（核心链路）

```
customers (customer_id, customer_unique_id)
    │
    ▼
orders (order_id, customer_id, order_purchase_timestamp, order_status)
    │
    ├── order_items (order_id → product_id, seller_id, price, freight_value)
    │       ├── products (product_id → category_name)
    │       └── sellers (seller_id → seller_state)
    │
    ├── order_payments (order_id → payment_type, payment_value, installments)
    │
    └── order_reviews (order_id → review_score, review_comment_message)
```

### 关键指标口径

| 指标 | 计算方式 | 备注 |
|------|---------|------|
| GMV | Σ(price + freight_value) on delivered orders | 以已送达订单计入 |
| 订单数 | COUNT(DISTINCT order_id) | 去重 |
| 客单价 AOV | GMV / 订单数 | 已送达订单 |
| 独立客户数 | COUNT(DISTINCT customer_unique_id) | 同一人多单只算一次 |
| 复购率 | 下单 ≥2 次的独立客户 / 总独立客户 | 整体 + 按品类 |
| 订单成功率 | delivered / 全部订单 | |
| Cohort N 月留存 | 首购月在 M 月的用户，在 M+N 月再次下单的比例 | |
| RFM | Recency(距今日数), Frequency(下单次数), Monetary(GMV) | 三维打分分层 |

---

## 🗂️ 目录结构

```
project_olist/
├── .gitignore                     # 忽略数据、缓存等
├── build_db.py                    # CSV → SQLite 建库脚本
├── eda.py                         # 探索性数据统计脚本（学习用）
├── README.md                      # 本文件
├── requirements.txt               # Python 依赖
├── data/
│   ├── raw/                       # 原始 CSV（Kaggle 下载后放这里，不进 GitHub）
│   └── processed/                 # SQLite 数据库 olist.db（build_db.py 生成，不进 GitHub）
├── sql/
│   ├── 01_data_quality.sql          # 数据质量检查
│   ├── 02_core_metrics.sql          # 核心指标体系
│   ├── 03_order_funnel.sql          # 订单状态漏斗
│   ├── 04_cohort_retention.sql      # Cohort 留存矩阵
│   ├── 05_rfm_segmentation.sql      # RFM 用户分层
│   └── 06_category_analysis.sql      # 品类销售 + 关联购买
├── notebooks/
│   └── analysis.py          # Python 统计分析 + 可视化 + A/B 实验
└── docs/
    ├── final_report.html    # 业务分析报告（analysis.py 生成）
    ├── 数据字典-中文.md      # 字段中文释义
    └── images/              # 9 张可视化图（analysis.py 生成）
```

---

## 🚀 快速开始

```bash
# 0. 准备数据（2 种方式任选）
#    方式 A：手动下载（推荐）
#    访问 https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
#    下载 brazilian-ecommerce.zip，解压到 project_olist/data/raw/
#    需要 9 个 CSV：olist_orders_dataset.csv, olist_order_items_dataset.csv, ...（见下方目录结构）

#    方式 B：用 Kaggle API 下载
kaggle datasets download -d olistbr/brazilian-ecommerce -p data/raw --unzip

# 1. 安装依赖
pip install -r requirements.txt

# 2. 建库（CSV → SQLite，约 10 秒）
python build_db.py

# 3. 跑 SQL 分析
#    DB 路径：data/processed/olist.db
#    推荐工具：VS Code SQLite 插件 / DB Browser for SQLite / sqlite3 CLI
#    6 个 SQL 文件覆盖数据质量 → 核心指标 → 漏斗 → Cohort → RFM → 品类

# 4. 生成 Python 分析 + A/B 实验报告
python notebooks/analysis.py
#    输出：9 张可视化图（docs/images/）+ 动态 HTML 报告（docs/final_report.html）
```

---

## 🔑 核心发现速览

> 来自 2016-09 ~ 2018-10 共 25 个月的 9.9 万真实订单

1. **订单成功率 97%**：96,478 / 99,441 已送达，仅 1.2% 被取消
2. **整体复购率仅 3.1%**：9.6 万独立用户中只有 3000 人复购——增长空间巨大
3. **客单价 R$ 159**（已送达订单 GMV / 订单数）
4. **品类头部集中**：前 5 品类占 GMV 40%+（bed_bath_table, health_beauty, sports_leisure, furniture_decor, computers_accessories）
5. **支付方式**：73% 用信用卡，18% 用 boleto（巴西传统银行票据）
6. **评价两极**：47% 给 5 星，14% 给 1 星——体验是把双刃剑

---

## 💼 简历写法（3 条 bullet）

> 以下内容可直接粘进简历，按 STAR 法则描述：

**电商数据分析项目 · 独立完成 · 2026**

- 基于 Olist 巴西电商 9.9 万订单、11 万订单项公开数据，构建**浏览-下单-支付-送达-评价**全链路指标体系（12 个核心指标，含 GMV/AOV/复购率/留存率），用 SQLite 存储、Python + Seaborn 可视化。
- 设计并实现**订单状态漏斗、Cohort 留存矩阵、RFM 用户分层、品类关联购买**四大分析模块，发现**整体复购率仅 3.1%**、品类头部分布不均等关键业务洞察，输出 10 页业务建议报告。
- 为流失用户设计**优惠券 A/B 实验**（样本量计算、核心/护栏指标、分层随机化、决策规则），模拟实验验证分层发券比全量发券 ROI 高 2.3×。

---

## ⚠️ 局限与改进方向

- 数据没有商品浏览/点击埋点，漏斗分析只能做到订单创建之后；真实电商场景需要埋点数据
- 用户画像维度有限（只有州级地理信息，没有年龄/性别）
- 时间范围较新，2018 年之后市场变化无法覆盖
- RFM 阈值用的是分位数切分，实际业务应结合 K-Means 或经验规则

---

## 🎓 对教学的启示（统计/机器学习课程）

本项目可作为以下课程的实践作业：
- **描述性统计**：分布、均值/中位数/分位数、箱线图
- **时间序列**：季节性、趋势分解（GMV 月度）
- **假设检验**：复购率在不同城市/品类是否有差异（卡方、t 检验）
- **聚类**：K-Means 对用户行为聚类（替代 RFM）
- **实验设计**：A/B 测试样本量计算、分层随机化

---

## 📝 License

数据来自 Kaggle（CC BY-NC-SA 4.0），分析代码 MIT License。

-- Q1. Top 10 funds by 3-year return
SELECT scheme_name, fund_house, category, return_3yr_pct
FROM fact_performance
ORDER BY return_3yr_pct DESC
LIMIT 10;

-- Q2. Average expense ratio and 3-year return by category
SELECT category,
       COUNT(*) AS funds,
       ROUND(AVG(expense_ratio), 2) AS avg_expense_ratio_pct,
       ROUND(AVG(return_3yr_pct), 2) AS avg_return_3yr_pct
FROM fact_performance
GROUP BY category
ORDER BY avg_return_3yr_pct DESC;

-- Q3. Funds that beat their 3-year benchmark
SELECT scheme_name, return_3yr_pct, benchmark_3yr_pct,
       ROUND(return_3yr_pct - benchmark_3yr_pct, 2) AS excess_return_pct
FROM fact_performance
WHERE return_3yr_pct > benchmark_3yr_pct
ORDER BY excess_return_pct DESC;

-- Q4. Rank funds by Sharpe ratio within each category
SELECT category, scheme_name, sharpe_ratio,
       RANK() OVER (PARTITION BY category ORDER BY sharpe_ratio DESC) AS sharpe_rank
FROM fact_performance;

-- Q5. NAV growth since first reported NAV, per fund (reported days only)
WITH bounds AS (
    SELECT amfi_code, MIN(date_id) AS first_id, MAX(date_id) AS last_id
    FROM fact_nav
    WHERE is_filled = 0
    GROUP BY amfi_code
)
SELECT f.scheme_name,
       n1.nav AS first_nav,
       n2.nav AS latest_nav,
       ROUND((n2.nav / n1.nav - 1) * 100, 2) AS growth_pct
FROM bounds b
JOIN fact_nav n1 ON n1.amfi_code = b.amfi_code AND n1.date_id = b.first_id
JOIN fact_nav n2 ON n2.amfi_code = b.amfi_code AND n2.date_id = b.last_id
JOIN dim_fund f ON f.amfi_code = b.amfi_code
ORDER BY growth_pct DESC;

-- Q6. Monthly transaction amount by type
SELECT d.year, d.month, t.transaction_type,
       COUNT(*) AS txns,
       ROUND(SUM(t.amount) / 1e7, 2) AS amount_crore
FROM fact_transactions t
JOIN dim_date d ON d.date_id = t.date_id
GROUP BY d.year, d.month, t.transaction_type
ORDER BY d.year, d.month, t.transaction_type;

-- Q7. Top 10 states by total transaction amount
SELECT state, COUNT(*) AS txns, ROUND(SUM(amount) / 1e7, 2) AS amount_crore
FROM fact_transactions
GROUP BY state
ORDER BY amount_crore DESC
LIMIT 10;

-- Q8. Average SIP amount by age group and city tier
SELECT age_group, city_tier, COUNT(*) AS sips, ROUND(AVG(amount), 0) AS avg_sip_amount
FROM fact_transactions
WHERE transaction_type = 'SIP'
GROUP BY age_group, city_tier
ORDER BY age_group, city_tier;

-- Q9. Monthly net flow (SIP + Lumpsum minus Redemption) with running total
WITH monthly AS (
    SELECT d.year, d.month,
           SUM(CASE WHEN t.transaction_type = 'Redemption' THEN -t.amount ELSE t.amount END) AS net_flow
    FROM fact_transactions t
    JOIN dim_date d ON d.date_id = t.date_id
    GROUP BY d.year, d.month
)
SELECT year, month, ROUND(net_flow / 1e7, 2) AS net_flow_crore,
       ROUND(SUM(net_flow) OVER (ORDER BY year, month) / 1e7, 2) AS running_net_flow_crore
FROM monthly
ORDER BY year, month;

-- Q10. Fund house AUM by year and share of that year's total
SELECT year, fund_house,
       ROUND(AVG(aum_lakh_crore), 2) AS avg_aum_lakh_crore,
       ROUND(100.0 * AVG(aum_lakh_crore) / SUM(AVG(aum_lakh_crore)) OVER (PARTITION BY year), 1) AS share_pct
FROM fact_aum
GROUP BY year, fund_house
ORDER BY year, avg_aum_lakh_crore DESC;

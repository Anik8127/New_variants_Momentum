# ----------------------------
# Import required libraries
# ----------------------------
import pyodbc
import numpy as np
import pandas as pd
from pandas.tseries.offsets import DateOffset, MonthEnd
import os

# ----------------------------
# Database connection details
# ----------------------------
server_name = 'EC2AMAZ-T788U89'
user_name = 'of_user'
database_name = 'OF_LIVE_CLONE'
password = 'Ocean$Finvest@2024'

# ----------------------------
# Establish SQL Server connection using pyodbc
# ----------------------------
connection = pyodbc.connect(
    f'DRIVER={{ODBC Driver 17 for SQL Server}};'
    f'SERVER={server_name};'
    f'DATABASE={database_name};'
    f'UID={user_name};'
    f'PWD={password}'
)

# ----------------------------
# Fetch historical NAV data
# ----------------------------
hist_nav = pd.read_sql(
    '''
    SELECT
        scheme_id,
        schemeISIN,
        hn.Value_Date,
        hn.Value,
        mstar_id,
        sc.Name as category,
        ssc.name as subcategory
    FROM [dbo].[scheme_historical_nav] AS hn
    INNER JOIN [dbo].[scheme_master] AS m
        ON m.id = hn.scheme_id
    INNER JOIN [dbo].[scheme_category] AS sc
        ON m.categoryid = sc.id
    INNER JOIN [dbo].[scheme_subcategory] AS ssc
        ON m.subcategory_id = ssc.id
    WHERE option_id = 1
      AND scheme_type = 'R'
      AND Value_Date > '2017-12-31'
      AND sc.Name = 'Equity'
    ''',
    connection
)

# ----------------------------
# Fetch scheme master metadata
# ----------------------------
sm = pd.read_sql(
    """
    SELECT
        m.id              AS scheme_id,
        m.amc_id,
        m.mstar_id,
        m.name            AS scheme_name,
        m.ms_fullname,
        sc.id             AS category,
        ssc.name          AS subcategory
    FROM dbo.scheme_master m
    INNER JOIN dbo.scheme_category sc
        ON m.categoryid = sc.id
    INNER JOIN dbo.scheme_subcategory ssc
        ON m.subcategory_id = ssc.id
    """,
    connection
)

# ----------------------------
# Fetch scheme risk & ratio metrics
# ----------------------------
srr = pd.read_sql(
    '''
    select * from [dbo].[scheme_riskratio] as srr
    INNER JOIN [dbo].[scheme_master] AS m
        ON m.id = srr.scheme_id
    INNER JOIN [dbo].[scheme_category] AS sc
        ON m.categoryid = sc.id
    INNER JOIN [dbo].[scheme_subcategory] AS ssc
        ON m.subcategory_id = ssc.id
    WHERE option_id = 1
      AND scheme_type = 'R'
      AND sc.Name = 'Equity'
    '''
    , connection)

srr = srr[['scheme_id',
           'StandardDeviation1Yr',
           'StandardDeviation3Yr',
           'SharpeRatio1Yr',
           'SharpeRatio3Yr',
           'SortinoRatio1Yr',
           'SortinoRatio3Yr',
           'Information1Yr',
           'Information3Yr',
           'Treynor1Yr',
           'Treynor3Yr'
]]

# ----------------------------
# Prepare data
# ----------------------------
df = hist_nav.copy()
df['Value_Date'] = pd.to_datetime(df['Value_Date'])
df = df.sort_values(['scheme_id', 'Value_Date'])

last_date = df['Value_Date'].max()
end_reference = (last_date - MonthEnd(1))
start_reference = (end_reference - DateOffset(years=5)) + pd.offsets.MonthBegin(0)

# ----------------------------
# Rolling returns functions
# ----------------------------
def compute_rolling_returns(df, start_reference, end_reference, window_years):
    month_starts = pd.date_range(start=start_reference, end=end_reference, freq='MS')
    windows = [
        (start, (start + DateOffset(years=window_years)) - DateOffset(days=1))
        for start in month_starts
    ]

    df_filtered = df[
        df['Value_Date'].between(start_reference, end_reference + DateOffset(years=window_years))
    ]

    rolling_records = []
    for scheme_id, g in df_filtered.groupby('scheme_id', sort=False):
        g = g.sort_values('Value_Date')
        for start, end in windows:
            start_row = g[g['Value_Date'] >= start].head(1)
            end_row = g[g['Value_Date'] <= end].tail(1)
            if not start_row.empty and not end_row.empty:
                start_val = start_row['Value'].values[0]
                end_val = end_row['Value'].values[0]
                rolling_records.append({
                    'scheme_id': scheme_id,
                    'window_start': start,
                    'window_end': end,
                    f'rolling_{window_years}yr_return_%': (end_val / start_val - 1) * 100
                })

    rolling_df = pd.DataFrame(rolling_records)
    return rolling_df.sort_values(['scheme_id', 'window_start']).reset_index(drop=True)

def compute_rolling_returns_6m(df, start_reference, end_reference, window_years):
    window_months = int(round(window_years * 12))
    month_starts = pd.date_range(start=start_reference, end=end_reference, freq='MS')
    windows = [
        (start, (start + DateOffset(months=window_months)) - DateOffset(days=1))
        for start in month_starts
    ]

    df_filtered = df[
        df['Value_Date'].between(start_reference, end_reference + DateOffset(months=window_months))
    ]

    rolling_records = []
    for scheme_id, g in df_filtered.groupby('scheme_id', sort=False):
        g = g.sort_values('Value_Date')
        for start, end in windows:
            start_row = g[g['Value_Date'] >= start].head(1)
            end_row = g[g['Value_Date'] <= end].tail(1)
            if not start_row.empty and not end_row.empty:
                start_val = start_row['Value'].values[0]
                end_val = end_row['Value'].values[0]
                rolling_records.append({
                    'scheme_id': scheme_id,
                    'window_start': start,
                    'window_end': end,
                    f'rolling_{window_years}yr_return_%': (end_val / start_val - 1) * 100
                })

    rolling_df = pd.DataFrame(rolling_records)
    return rolling_df.sort_values(['scheme_id', 'window_start']).reset_index(drop=True)

# ----------------------------
# Compute rolling returns
# ----------------------------
rr_3yrs = (
    df.groupby("subcategory")
      .apply(lambda x: compute_rolling_returns(x, start_reference, end_reference, 3))
).reset_index().drop(columns=['level_1'])

rr_1yr = (
    df.groupby("subcategory")
      .apply(lambda x: compute_rolling_returns(x, start_reference, end_reference, 1))
).reset_index().drop(columns=['level_1'])

# ----------------------------
# Process risk ratios
# ----------------------------
df_long = srr.melt(id_vars=["scheme_id"], var_name="Metric", value_name="Value")
df_long["TimePeriod"] = df_long["Metric"].str.extract(r"(\d+Yr)")
df_long["RatioName"] = df_long["Metric"].str.replace(r"\d+Yr", "", regex=True)
df_long = df_long.merge(sm[['scheme_id', 'subcategory']], on='scheme_id', how='left')

# ----------------------------
# Compute 6-month returns
# ----------------------------
start_6m = (end_reference - DateOffset(years=1)) + pd.offsets.MonthBegin(0)
returns_6m = compute_rolling_returns_6m(df, start_6m, end_reference, 0.5)
returns_6m = returns_6m[returns_6m['window_end'] <= end_reference]
returns_6m = returns_6m.merge(sm[['scheme_id', 'subcategory']], on='scheme_id', how='left')
returns_6m = returns_6m[['subcategory', 'scheme_id', 'rolling_0.5yr_return_%']].rename(columns={'rolling_0.5yr_return_%':'Value'})

# ----------------------------
# Process returns for scoring
# ----------------------------
returns_1yr = rr_1yr.copy()
returns_1yr['Metric'] = '1yr Returns'
returns_1yr = returns_1yr[returns_1yr['window_end'] <= end_reference]
returns_1yr.rename(columns={'rolling_1yr_return_%':'Value'}, inplace=True)

returns_3yr = rr_3yrs.copy()
returns_3yr['Metric'] = '3yr Returns'
returns_3yr = returns_3yr[returns_3yr['window_end'] <= end_reference]
returns_3yr['Value'] = ((1 + returns_3yr['rolling_3yr_return_%'] / 100) ** (1/3) - 1) * 100

avg_1yr_returns = returns_1yr.groupby(by=['scheme_id', 'Metric', 'subcategory'])['Value'].mean().reset_index()
avg_3yr_returns = returns_3yr.groupby(by=['scheme_id', 'Metric', 'subcategory'])['Value'].mean().reset_index()

# ----------------------------
# Scoring functions
# ----------------------------
def compute_rolling_returns_score(file_1yr, file_3yr):
    avg_returns = pd.concat([file_1yr, file_3yr])
    avg_returns['min'] = avg_returns.groupby(by=['Metric', 'subcategory'])['Value'].transform('min')
    avg_returns['max'] = avg_returns.groupby(by=['Metric', 'subcategory'])['Value'].transform('max')
    avg_returns['mean'] = avg_returns.groupby(by=['Metric', 'subcategory'])['Value'].transform('mean')
    avg_returns['Score'] = np.where(
        avg_returns['Value'] > avg_returns['mean'],
        (avg_returns['Value'] * 100) / avg_returns['max'],
        (avg_returns['Value'] * 50) / avg_returns['mean']
    )
    avg_returns['Rolling Returns'] = avg_returns['Score'] * 0.5
    rolling_returns = avg_returns.groupby(by=['subcategory', 'scheme_id'])['Rolling Returns'].sum().reset_index()
    return rolling_returns

def compute_ratios_score(ratios):
    ratios = ratios[ratios['RatioName'].isin(['Sharpe', 'Sortino', 'Treynor', 'Information'])]
    ratios['scaled value'] = (
        ratios.groupby('subcategory')['Value']
        .transform(lambda x: (x - x.min()) / (x.max() - x.min()) * 100)
    )
    ratios['risk_reward'] = np.where(ratios['TimePeriod'] == '1Yr', ratios['scaled value'] * 0.65,
                             np.where(ratios['TimePeriod'] == '3Yr', ratios['scaled value'] * 0.35, np.nan))
    final_ratios = ratios.groupby(['subcategory','scheme_id', 'RatioName'])['risk_reward'].sum() \
                  .reset_index() \
                  .groupby(by=['subcategory', 'scheme_id'])['risk_reward'].mean() \
                  .reset_index()
    return final_ratios

def compute_sd_score(sd):
    sd['min'] = sd.groupby('subcategory')['Value'].transform('min')
    sd['max'] = sd.groupby('subcategory')['Value'].transform('max')
    sd['mean'] = sd.groupby('subcategory')['Value'].transform('mean')
    sd['scaled value'] = (
        ((sd['mean'] - sd['Value']) - (sd['mean'] - sd['max'])) /
        (sd['max'] - sd['min']) * 100
    )
    sd['sd'] = np.where(sd['TimePeriod'] == '1Yr', sd['scaled value'] * 0.60,
                 np.where(sd['TimePeriod'] == '3Yr', sd['scaled value'] * 0.40, np.nan))
    final_sd = sd.groupby(['subcategory', 'scheme_id', 'RatioName'])['sd'].sum().reset_index()
    return final_sd

def compute_6m_returns_score(returns_6m):
    returns_6m['min'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('min')
    returns_6m['max'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('max')
    returns_6m['mean'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('mean')
    returns_6m['6m_Returns'] = np.where(
        returns_6m['Value'] > returns_6m['mean'],
        (returns_6m['Value'] * 100) / returns_6m['max'],
        (returns_6m['Value'] * 50) / returns_6m['mean']
    )
    return returns_6m[['scheme_id', '6m_Returns', 'subcategory']]

# ----------------------------
# Compute scores
# ----------------------------
rolling_returns = compute_rolling_returns_score(avg_1yr_returns, avg_3yr_returns)
final_ratios = compute_ratios_score(df_long)
sd_data = df_long[df_long['RatioName'] == 'StandardDeviation']
final_sd = compute_sd_score(sd_data)
returns_6_mths = compute_6m_returns_score(returns_6m)

# ----------------------------
# Final score and ranking
# ----------------------------
final_df = rolling_returns.merge(final_ratios[['scheme_id', 'risk_reward']], how='left', on='scheme_id') \
                         .merge(final_sd[['scheme_id', 'sd']], how='left', on='scheme_id') \
                         .merge(returns_6_mths[['scheme_id', '6m_Returns']], how='left', on='scheme_id')

final_df['Score'] = (
    final_df['Rolling Returns'] * 0.4 +
    final_df['risk_reward'] * 0.4 +
    final_df['sd'] * 0.1 +
    final_df['6m_Returns'] * 0.1
)

final_df['Score'].fillna(0, inplace=True)
final_df['Rank'] = (
    final_df
    .groupby('subcategory')['Score']
    .rank(method='dense', ascending=False)
    .astype(int)
)
final_df = final_df.sort_values(['subcategory', 'Rank'])

# ----------------------------
# Merge with scheme master and save CSV
# ----------------------------
ranks_df = final_df.merge(sm, how='left', on='scheme_id')

# Create output directory if it doesn't exist
output_dir = r"C:\Users\anike\Desktop\Ocean_dev\Rankings_Output"
os.makedirs(output_dir, exist_ok=True)

file_path = os.path.join(output_dir, f"Rankings_1st_{end_reference.strftime('%Y-%m')}.csv")
ranks_df.to_csv(file_path, index=False)

print(f"Rankings CSV saved to: {file_path}")

# Close connection
connection.close()
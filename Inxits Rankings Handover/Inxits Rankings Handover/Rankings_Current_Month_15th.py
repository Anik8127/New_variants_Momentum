

# ----------------------------
# Import required libraries
# ----------------------------

import pyodbc
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from datetime import datetime, timedelta
import pyodbc
import pandas as pd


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
cursor = connection.cursor()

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
      --AND ssc.name = 'Small-Cap'
      
    ''',
    connection
)
hist_nav


# In[12]:

# ----------------------------
# Create Year-Month column for time-based aggregation
# ----------------------------
hist_nav['Year-Month'] = hist_nav['Value_Date'].dt.to_period('M').astype(str)
hist_nav


# In[13]:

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

sm




df = hist_nav
df




import pandas as pd

# Ensure Value_Date is datetime
df['Value_Date'] = pd.to_datetime(df['Value_Date'])

# Get max date in data
max_date = df['Value_Date'].max()

# Create 15th of the max date's month
cutoff_date = max_date.replace(day=15)
print(max_date)

# Filter data
df = df[df['Value_Date'] <= cutoff_date]

df



print('max_date:',df['Value_Date'].max())


# In[17]:


import pandas as pd
from pandas.tseries.offsets import DateOffset, MonthEnd

# --- Load your dataframe ---
# Assuming df has columns: ['Id', 'scheme_id', 'Value', 'Value_Date']
# df = pd.read_sql(...) or however you're reading it

df['Value_Date'] = pd.to_datetime(df['Value_Date'])
df = df.sort_values(['scheme_id', 'Value_Date'])

# --- Step 1: Define rolling window range ---
# Get last available date
last_date = df['Value_Date'].max()

# Last date of previous month
# end_reference = (last_date - MonthEnd(1))
import pandas as pd
from pandas.tseries.offsets import DateOffset


# ----------------------------
# Calculate start of 5-year rolling window
# ----------------------------

end_reference = pd.to_datetime(last_date)
print('end reference:', end_reference)
# Start date = 5 years before the reference month start
start_reference = (end_reference - DateOffset(years=5)) + pd.offsets.MonthBegin(0)





import pandas as pd
from pandas.tseries.offsets import DateOffset

def compute_rolling_returns(df, start_reference, end_reference, window_years):
    """
    Computes rolling returns for any window (1yr, 3yr, 5yr, etc.)
    
    Parameters
    ----------
    df : pandas DataFrame
        Must contain 'scheme_id', 'Value_Date', 'Value'
    start_reference : datetime
    end_reference : datetime
    window_years : int
        Number of years for rolling return window. Example: 1, 3, 5
    
    Returns
    -------
    pandas DataFrame
        Contains scheme_id, window_start, window_end, rolling_Xyr_return_%
    """

    # --- Step 1: Generate month-start dates ---
    month_starts = pd.date_range(start=start_reference, end=end_reference, freq='MS')

    # --- Step 2: Create rolling windows based on input years ---
    # windows = [
    #     (start, (start + DateOffset(years=window_years)) - DateOffset(days=1))
    #     for start in month_starts
    # ]

    windows = [
        (
            start.replace(day=15),
            (start.replace(day=15) + DateOffset(years=window_years)) - DateOffset(days=1)
        )
        for start in month_starts
    ]
    # print(windows)

    # --- Step 3: Filter data for performance ---
    df_filtered = df[
        df['Value_Date'].between(start_reference, end_reference + DateOffset(years=window_years))
    ]

    rolling_records = []

    # --- Step 4: Compute returns ---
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
    rolling_df = rolling_df.sort_values(['scheme_id', 'window_start']).reset_index(drop=True)

    return rolling_df


# -------------------------------------------------
# Compute 3-Year Rolling Returns (by subcategory)
# -----------------------------------------------


rr_3yrs = (
    df.groupby("subcategory")
      .apply(lambda x: compute_rolling_returns(
          x,
          start_reference,
          end_reference,
          3
      ))
).reset_index().drop(columns=['level_1'])

rr_3yrs




# -------------------------------------------------
# Compute 1-Year Rolling Returns (by subcategory)
# -----------------------------------------------


rr_1yr = (
    df.groupby("subcategory")
      .apply(lambda x: compute_rolling_returns(
          x,
          start_reference,
          end_reference,
          1
      ))
).reset_index().drop(columns=['level_1'])

rr_1yr


# In[24]:


# rr_1yr.to_excel('C:\\Users\\Administrator\\Downloads\\15th\\1 yr rolling returns.xlsx', index=False)
# rr_3yrs.to_excel('C:\\Users\\Administrator\\Downloads\\15th\\3 yr rolling returns.xlsx', index=False)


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
      --AND ssc.name = 'Small-Cap'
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
srr


# ----------------------------
# Convert wide risk metrics to long format
# ----------------------------



# Assuming your dataframe is named df
id_col = "scheme_id"

df_long = srr.melt(
    id_vars=[id_col],
    var_name="Metric",
    value_name="Value"
)

df_long




import re
df_long["TimePeriod"] = df_long["Metric"].str.extract(r"(\d+Yr)")
df_long["RatioName"] = df_long["Metric"].str.replace(r"\d+Yr", "", regex=True)
df_long


# In[29]:


sm


# In[30]:


df_long = df_long.merge(sm[['scheme_id', 'subcategory']], on='scheme_id', how='left')
df_long


# In[31]:


# srr.columns


# In[32]:


# df_long.to_excel('C:\\Users\\Administrator\\Downloads\\15th\\db_ratios.xlsx', index=False)


# In[33]:


df_long['RatioName'].unique()


# -------------------------------------------------
# modifying rolling returns to get returns of 6 months
# -----------------------------------------------



import pandas as pd
from pandas.tseries.offsets import DateOffset

def compute_rolling_returns_new(df, start_reference, end_reference, window_years):
    """
    Computes rolling returns for any window (1yr, 3yr, 5yr, 0.5yr etc.)
    Rolling windows start on the 15th of each month.
    """

    # ---- convert years → months (DateOffset requires integers) ----
    window_months = int(round(window_years * 12))

    # ---- Step 1: month starts ----
    month_starts = pd.date_range(start=start_reference, end=end_reference, freq='MS')

    # ---- Step 2: rolling windows (15th-based) ----
    windows = [
        (
            start.replace(day=15),
            (start.replace(day=15) + DateOffset(months=window_months)) - DateOffset(days=1)
        )
        for start in month_starts
    ]

    # ---- Step 3: pre-filter dataframe for performance ----
    df_filtered = df[
        df['Value_Date'].between(
            start_reference,
            end_reference + DateOffset(months=window_months)
        )
    ]

    rolling_records = []

    # ---- Step 4: compute rolling returns ----
    for scheme_id, g in df_filtered.groupby('scheme_id', sort=False):
        g = g.sort_values('Value_Date')

        for start, end in windows:
            start_row = g[g['Value_Date'] >= start].head(1)
            end_row = g[g['Value_Date'] <= end].tail(1)

            if not start_row.empty and not end_row.empty:
                start_val = start_row['Value'].iloc[0]
                end_val = end_row['Value'].iloc[0]

                rolling_records.append({
                    'scheme_id': scheme_id,
                    'window_start': start,
                    'window_end': end,
                    f'rolling_{window_years}yr_return_%': (end_val / start_val - 1) * 100
                })

    return (
        pd.DataFrame(rolling_records)
        .sort_values(['scheme_id', 'window_start'])
        .reset_index(drop=True)
    )


# In[36]:


import pandas as pd
from pandas.tseries.offsets import DateOffset, MonthEnd

# --- Load your dataframe ---
# Assuming df has columns: ['Id', 'scheme_id', 'Value', 'Value_Date']
# df = pd.read_sql(...) or however you're reading it

df['Value_Date'] = pd.to_datetime(df['Value_Date'])
df = df.sort_values(['scheme_id', 'Value_Date'])

# --- Step 1: Define rolling window range ---
# Get last available date
last_date = df['Value_Date'].max()

# Last date of previous month
# end_reference = (last_date - MonthEnd(0))

# Start date = 5 years before the reference month start
start_reference = (end_reference - DateOffset(years=1)) + pd.offsets.MonthBegin(0)


# -------------------------------------------------
# Compute 6 months Rolling Returns (by subcategory)
# -----------------------------------------------


returns_6m = compute_rolling_returns_new(df, start_reference, end_reference, 0.5)
returns_6m


# In[37]:

# -------------------------------------------------
# selecting last window to get latest 6 months
# -----------------------------------------------

# returns_6m_end = returns_6m[returns_6m['window_end'] <= end_reference]
returns_6m_end = returns_6m[returns_6m['window_end'] == returns_6m['window_end'].max()]
returns_6m_end


# In[ ]:







# In[38]:


returns_6m_end = returns_6m_end.merge(sm[['scheme_id', 'subcategory']], on='scheme_id', how='left')
returns_6m_end


# In[39]:


# returns_6m_end.to_excel('C:\\Users\\Administrator\\Downloads\\15th\\returns_6m.xlsx', index=False)


# In[40]:


# returns_1yr = pd.read_excel('1 yr rolling returns.xlsx')
returns_1yr = rr_1yr
returns_1yr


# In[41]:


returns_1yr = rr_1yr
returns_1yr['Metric'] = '1yr Returns'
returns_1yr = returns_1yr[returns_1yr['window_end']<=end_reference]

returns_1yr.rename(columns={'rolling_1yr_return_%':'Value'}, inplace=True)


returns_3yr = rr_3yrs
returns_3yr['Metric'] = '3yr Returns'
returns_3yr = returns_3yr[returns_3yr['window_end']<=end_reference]
returns_3yr

returns_3yr['Value'] = ((1 + returns_3yr['rolling_3yr_return_%'] / 100) ** (1/3) - 1) * 100
returns_3yr



# In[42]:


returns_1yr


# In[43]:

# -------------------------------------------------
# Calculating Average Returns accross Subcategory
# -----------------------------------------------

avg_1yr_returns = returns_1yr.groupby(by=['scheme_id', 'Metric', 'subcategory'])['Value'].mean().reset_index()
avg_1yr_returns['average_returns'] = avg_1yr_returns['Value'].mean()
avg_1yr_returns


# In[44]:


avg_3yr_returns = returns_3yr.groupby(by=['scheme_id', 'Metric', 'subcategory'])['Value'].mean().reset_index()
avg_3yr_returns['average_returns'] = avg_3yr_returns['Value'].mean()
avg_3yr_returns


# In[45]:


returns_6m = returns_6m_end
returns_6m = returns_6m[['subcategory', 'scheme_id', 'rolling_0.5yr_return_%']].rename(columns={'rolling_0.5yr_return_%':'Value'})
returns_6m


# In[46]:


ratios = df_long
ratios


# In[47]:

# -------------------------------------------------
# Calculating Rolling Returns(for ranking)
# -----------------------------------------------

def compute_rolling_returns(file_1yr, file_3yr):
    """
    Compute weighted rolling returns using 1yr and 3yr data.
    """
    # Process 1yr and 3yr files
    final_1yr = file_1yr[['scheme_id', 'Metric', 'Value', 'subcategory']]
    final_3yr = file_3yr[['scheme_id', 'Metric', 'Value', 'subcategory']]
    # final_3yr = final_3yr[final_3yr['Metric'] == '3yr Returns']

    # Combine 1yr and 3yr
    avg_returns = pd.concat([final_1yr, final_3yr])

    # Compute min, max, mean per metric
    avg_returns['min'] = avg_returns.groupby(by = ['Metric', 'subcategory'])['Value'].transform('min')
    avg_returns['max'] = avg_returns.groupby(by = ['Metric', 'subcategory'])['Value'].transform('max')
    avg_returns['mean'] = avg_returns.groupby(by = ['Metric', 'subcategory'])['Value'].transform('mean')

    # Compute score based on mean comparison
    avg_returns['Score'] = np.where(
        avg_returns['Value'] > avg_returns['mean'],
        (avg_returns['Value'] * 100) / avg_returns['max'],
        (avg_returns['Value'] * 50) / avg_returns['mean']
    )

    # Apply weight for rolling returns
    avg_returns['Rolling Returns'] = avg_returns['Score'] * 0.5

    # Aggregate to final rolling returns per fund
    rolling_returns = avg_returns.groupby(by = ['subcategory', 'scheme_id'])['Rolling Returns'].sum().reset_index()
    return rolling_returns


# In[48]:


rolling_returns = compute_rolling_returns(avg_1yr_returns, avg_3yr_returns)
rolling_returns



# -------------------------------------------------
# Calculating Ratios (for ranking)
# -----------------------------------------------




def compute_ratios(ratios):
    """
    Compute weighted risk-reward ratios (Sharpe, Sortino, Treynor, Information)
    """
    ratios = ratios
    ratios = ratios[['scheme_id', 'Ratios', 'Value', 'RatioName', 'TimePeriod', 'subcategory']]

    # Assign year based on ratio label
    # TimePeriod
    # ratios['Year'] = np.where(ratios['Ratios'].str.contains('1'), '1 yr',
    #                   np.where(ratios['Ratios'].str.contains('3'), '3 yr', np.nan))
    ratios['Year'] = ratios['TimePeriod']

    # Separate standard deviation
    sd = ratios[ratios['RatioName'] == 'StandardDeviation']

    # Keep only risk-reward ratios
    ratios = ratios[ratios['RatioName'].isin(['Sharpe', 'Sortino', 'Treynor', 'Information'])]

    # Compute min, max, mean, scaled value, and weighted risk-reward score
    ratios['min'] = ratios.groupby(by = ['subcategory', 'Ratios'])['Value'].transform('min')
    ratios['max'] = ratios.groupby(['subcategory', 'Ratios'])['Value'].transform('max')
    ratios['mean'] = ratios.groupby(['subcategory', 'Ratios'])['Value'].transform('mean')
    ratios['max-min'] = ratios['max'] - ratios['min']
    # ratios['scaled value'] = ((ratios['Value'] - ratios['min']) / (ratios['max'] - ratios['min'])) * 100
    ratios['scaled value'] = (
        ratios
        .groupby('subcategory')['Value']
        .transform(lambda x: (x - x.min()) / (x.max() - x.min()) * 100)
    )
    ratios['risk_reward'] = np.where(ratios['Year'] == '1Yr', ratios['scaled value'] * 0.65,
                             np.where(ratios['Year'] == '3Yr', ratios['scaled value'] * 0.35, np.nan))

    # Aggregate final risk_reward per fund
    final_ratios = ratios.groupby(['subcategory','scheme_id', 'RatioName'])['risk_reward'].sum() \
                  .reset_index() \
                  .groupby(by = ['subcategory', 'scheme_id'])['risk_reward'].mean() \
                  .reset_index()
    return final_ratios, sd


# In[53]:


final_ratios = compute_ratios(ratios)[0]
final_ratios


# In[54]:


compute_ratios(ratios)[1]


# In[55]:


# -------------------------------------------------
# Calculating SD (for ranking)
# -----------------------------------------------
def compute_sd(sd):
    """
    Compute weighted standard deviation (volatility) score
    """
    # Compute min, max, mean, scaled value
    sd['min'] = sd.groupby(by = ['subcategory', 'Ratios'])['Value'].transform('min')
    sd['max'] = sd.groupby(by = ['subcategory', 'Ratios'])['Value'].transform('max')
    sd['mean'] = sd.groupby(by = ['subcategory', 'Ratios'])['Value'].transform('mean')
    sd['max-min'] = sd['max'] - sd['min']
    # sd['scaled value'] = (((sd['mean'] - sd['Value']) - (sd['mean'] - sd['max'])) / sd['max-min']) * 100
    sd['min'] = sd.groupby('subcategory')['Value'].transform('min')
    sd['max'] = sd.groupby('subcategory')['Value'].transform('max')
    sd['scaled value'] = (
        ((sd['mean'] - sd['Value']) - (sd['mean'] - sd['max'])) /
        (sd['max'] - sd['min'])
    ) * 100


    # Weighted score by year
    sd['sd'] = np.where(sd['Year'] == '1Yr', sd['scaled value'] * 0.60,
                 np.where(sd['Year'] == '3Yr', sd['scaled value'] * 0.40, np.nan))
    # print(sd)


    # Aggregate final SD per fund
    final_sd = sd.groupby(['subcategory', 'scheme_id', 'RatioName'])['sd'].sum().reset_index()
    return final_sd



# In[56]:


final_sd = compute_sd(compute_ratios(ratios)[1])
final_sd


# In[57]:


returns_6m


# In[58]:


# -------------------------------------------------
# Calculating 6 months returns (for ranking)
# -----------------------------------------------
def compute_6m_returns(returns_6m):
    """
    Compute 6-month returns weighted score
    """
    returns_6m = returns_6m
    # returns_6m = returns_6m.rename(columns={'Return\n(Cumulative)': 'Return_Cumulative'})

    # Compute min, max, mean
    returns_6m['min'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('min')
    returns_6m['max'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('max')
    returns_6m['mean'] = returns_6m.groupby(by=['subcategory'])['Value'].transform('mean')

    # Weighted scoring based on mean comparison
    returns_6m['6m_Returns'] = np.where(
        returns_6m['Value'] > returns_6m['mean'],
        (returns_6m['Value'] * 100) / returns_6m['max'],
        (returns_6m['Value'] * 50) / returns_6m['mean']
    )
    return returns_6m[['scheme_id', '6m_Returns', 'subcategory']]


# In[59]:


returns_6_mths = compute_6m_returns(returns_6m)
returns_6_mths


# In[60]:

# -------------------------------------------------
# Calculating final score according to weightage
# -----------------------------------------------

def compute_final_score(rolling_returns, final_ratios, final_sd, returns_6m):
    """
    Combine all metrics and compute final weighted score
    """
    final_df = rolling_returns.merge(final_ratios[['scheme_id', 'risk_reward']], how='left', on='scheme_id') \
                             .merge(final_sd[['scheme_id', 'sd']], how='left', on='scheme_id') \
                             .merge(returns_6m[['scheme_id', '6m_Returns']], how='left', on='scheme_id')

    # Weighted score calculation
    final_df['Score'] = (
        final_df['Rolling Returns'] * 0.4 +
        final_df['risk_reward'] * 0.4 +
        final_df['sd'] * 0.1 +
        final_df['6m_Returns'] * 0.1
    )

    # Sort by final score descending
    final_df = final_df.sort_values(by='Score', ascending=False)
    return final_df


# In[61]:


final_df = compute_final_score(rolling_returns, final_ratios, final_sd, returns_6_mths).reset_index(drop=True)
final_df


# In[62]:


final_df['risk_reward'].unique()


# In[63]:


final_df['Score'].fillna(0, inplace=True)


# In[64]:


final_df['Rank'] = (
    final_df
    .groupby('subcategory')['Score']
    .rank(method='dense', ascending=False)
    .astype(int)
)

final_df = final_df.sort_values(['subcategory', 'Rank'])
final_df


# In[65]:


sm = pd.read_sql(
    """
    SELECT 
        m.id              AS scheme_id,
        m.amc_id,
        m.mstar_id,
        m.name            AS scheme_name,
        m.ms_fullname
    FROM dbo.scheme_master m
    """,
    
    connection
)




ranks_df = final_df.merge(sm, how='left', on='scheme_id')




from datetime import timedelta






import os
file_path = os.path.join(
    r"C:\Users\Administrator\Downloads\15th",
    f"Rankings_15th_{(end_reference).strftime('%Y-%m')}.csv"
)

ranks_df.to_csv(file_path, index=False)



import requests
def upload_file(file_path):
    url = "https://inxits-customer-api.ninjademo.in/api/upload-files"
    headers = {"accept": "application/json"}

    with open(file_path, "rb") as f:
        files = {"file": (file_path, f)}
        response = requests.post(url, headers=headers, files=files)

    return response.status_code, response.json()

# Example
status, resp = upload_file(file_path)
print(status, resp)

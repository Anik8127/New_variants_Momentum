import dash
from dash import dcc, html, Input, Output, State, clientside_callback
import dash_bootstrap_components as dbc
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import os

# --- Configuration ---
app = dash.Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
app.title = "Momentum Dashboard"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_DIR = os.path.join(BASE_DIR, "automation_csvs")
RETURNS_PATH = os.path.join(CSV_DIR, "Consolidated_Returns.csv")
PNL_PATH = os.path.join(CSV_DIR, "Master_PnL.csv")

# --- Robust Data Loading ---
def load_data():
    try:
        if not os.path.exists(RETURNS_PATH):
            return pd.DataFrame()
            
        df = pd.read_csv(RETURNS_PATH)
        df['Date'] = pd.to_datetime(df['Date'])
        
        # Categorize Assets: Vectorized approach
        conditions = [
            df['Ticker'].astype(str).str.contains('GOLDBEES', case=False, na=False),
            df['Ticker'].astype(str).str.contains('SILVERBEES', case=False, na=False),
            df['Ticker'].astype(str).str.contains('MOGSEC', case=False, na=False)
        ]
        choices = ['Gold', 'Silver', 'Debt']
        df['Category'] = np.select(conditions, choices, default='Equity')
        
        # Aggressive Sanitation (Fixes JSON Serialization errors)
        df = df.replace([np.inf, -np.inf], np.nan).fillna(0)
        return df
    except Exception as e:
        print(f"Error loading data: {e}")
        return pd.DataFrame()

df_full = load_data()

# Calculate Portfolio Daily Series
port_daily = pd.DataFrame()
if not df_full.empty:
    port_daily = df_full[['Date', 'Total_Portfolio_Value']].drop_duplicates(subset=['Date', 'Total_Portfolio_Value']).copy()
    port_daily = port_daily.sort_values('Date').set_index('Date')
    port_daily['Daily_Ret'] = port_daily['Total_Portfolio_Value'].pct_change().fillna(0)
    port_daily['Cum_Ret'] = (1 + port_daily['Daily_Ret']).cumprod()
    
    cummax = port_daily['Total_Portfolio_Value'].cummax().replace(0, 1) # Avoid div by zero
    port_daily['Drawdown'] = (port_daily['Total_Portfolio_Value'] - cummax) / cummax
    
    # Sanitize again
    port_daily = port_daily.replace([np.inf, -np.inf], np.nan).fillna(0)

# --- Layout Components ---

sidebar = html.Div(
    [
        html.H3("Momentum", className="display-6"),
        html.Hr(),
        html.P("Momentum + Hedge Strategy", className="lead"),
        dbc.Nav(
            [
                dbc.NavLink("Dashboard", href="/", active="exact"),
            ],
            vertical=True,
            pills=True,
        ),
        html.Hr(),
        html.Div([
             html.Label("Date Range"),
             dcc.DatePickerRange(
                id='date-picker',
                min_date_allowed=df_full['Date'].min().date() if not df_full.empty else None,
                max_date_allowed=df_full['Date'].max().date() if not df_full.empty else None,
                start_date=df_full['Date'].min().date() if not df_full.empty else None,
                end_date=df_full['Date'].max().date() if not df_full.empty else None,
                style={'width': '100%', 'font-size': '10px'}
            )
        ], className="mb-4"),
        dbc.Button("Download Report", id="print-btn", color="primary", className="mb-3"),
        html.Div(id="dummy-output", style={"display": "none"}) # For clientside callback
    ],
    className="sidebar",
    style={
        "position": "fixed", "top": 0, "left": 0, "bottom": 0, "width": "16rem",
        "padding": "2rem 1rem", "background-color": "#f8f9fa", "overflow-y": "auto"
    },
    id="sidebar-wrapper"
)

content = html.Div(
    id="page-content",
    style={"margin-left": "18rem", "margin-right": "2rem", "padding": "2rem 1rem"},
    className="content"
)

app.layout = html.Div([dcc.Location(id="url"), sidebar, content])

# --- Callbacks ---

# Clientside Callback for Printing
clientside_callback(
    """
    function(n_clicks) {
        if (n_clicks > 0) {
            window.print();
        }
        return "";
    }
    """,
    Output("dummy-output", "children"),
    Input("print-btn", "n_clicks"),
)

@app.callback(
    Output("page-content", "children"),
    Input("date-picker", "start_date"),
    Input("date-picker", "end_date")
)
def update_dashboard(start, end):
    if df_full.empty:
        return html.Div("No Data Available due to loading error.")
        
    # Filter Data
    mask_full = (df_full['Date'] >= start) & (df_full['Date'] <= end)
    df_filtered = df_full[mask_full]
    
    mask_daily = (port_daily.index >= start) & (port_daily.index <= end)
    daily_filtered = port_daily[mask_daily]
    
    if daily_filtered.empty:
        return html.Div("No data for selected range.")

    # KPI Calculations
    curr_val = daily_filtered['Total_Portfolio_Value'].iloc[-1]
    start_val = daily_filtered['Total_Portfolio_Value'].iloc[0]
    total_ret = (curr_val / start_val) - 1
    max_dd = daily_filtered['Drawdown'].min()
    
    # 1. KPI Row
    kpi_row = dbc.Row([
        dbc.Col(html.Div([
            html.H5("Total Value"),
            html.H2(f"₹{curr_val:,.0f}")
        ], className="value-box"), width=4),
        dbc.Col(html.Div([
            html.H5("Total Return"),
            html.H2(f"{total_ret:.1%}", style={"color": "green" if total_ret > 0 else "red"})
        ], className="value-box"), width=4),
        dbc.Col(html.Div([
            html.H5("Max Drawdown"),
            html.H2(f"{max_dd:.1%}", style={"color": "red"})
        ], className="value-box"), width=4),
    ], className="mb-4")
    
    # 2. Charts Row 1: Equity + Allocation
    fig_equity = px.line(daily_filtered, x=daily_filtered.index, y='Total_Portfolio_Value', 
                         title="Portfolio Performance")
    fig_equity.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=40, b=20))
    
    # Asset Allocation (Last Day)
    last_day_df = df_filtered[df_filtered['Date'] == df_filtered['Date'].max()]
    alloc = last_day_df.groupby('Category')['Buy_Hold_Value'].sum().reset_index()
    fig_pie = px.pie(alloc, values='Buy_Hold_Value', names='Category', hole=0.4, title="Current Asset Allocation",
                     color='Category', color_discrete_map={'Equity': '#007bff', 'Gold': '#ffc107', 'Silver': '#6c757d', 'Debt': '#28a745'})
    fig_pie.update_layout(margin=dict(l=20, r=20, t=40, b=20))
    
    row_1 = dbc.Row([
        dbc.Col(dbc.Card(dcc.Graph(figure=fig_equity), body=True), width=8),
        dbc.Col(dbc.Card(dcc.Graph(figure=fig_pie), body=True), width=4),
    ], className="mb-4")
    
    # 3. Charts Row 2: Drawdown + Heatmap
    fig_dd = px.area(daily_filtered, x=daily_filtered.index, y='Drawdown', title="Drawdown Profile")
    fig_dd.update_traces(line_color="red", fillcolor="rgba(255,0,0,0.2)")
    fig_dd.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=40, b=20))
    
    # Heatmap
    # Resample full daily to monthly for heatmap logic
    m_df = daily_filtered['Total_Portfolio_Value'].resample('ME').last().pct_change().to_frame(name='Return')
    m_df['Year'] = m_df.index.year
    m_df['Month'] = m_df.index.strftime('%b')
    m_df['MonthNum'] = m_df.index.month
    pivot = m_df.pivot(index='Year', columns='MonthNum', values='Return')
    import calendar
    month_names = {i: calendar.month_abbr[i] for i in range(1, 13)}
    pivot.rename(columns=month_names, inplace=True)
    
    # Custom Heatmap with conditional text color
    fig_heat = px.imshow(pivot, 
                         text_auto=False, # Disable auto text to use custom annotations
                         color_continuous_scale='RdYlGn', 
                         origin='lower', 
                         title="Monthly Returns")
    
    # Generate Annotations for conditional text color
    annotations = []
    for y in pivot.index:
        for x in pivot.columns:
            val = pivot.loc[y, x]
            if pd.isna(val): continue
            
            # Logic: Positive -> Black Text (on Green/Yellow), Negative -> White Text (on Red)
            text_color = "black" if val >= 0 else "white"
            annotations.append(dict(
                x=x, y=y,
                text=f"{val:.1%}",
                showarrow=False,
                font=dict(color=text_color)
            ))
            
    fig_heat.update_layout(annotations=annotations, xaxis_title=None, yaxis_title=None)
    
    row_2 = dbc.Row([
        dbc.Col(dbc.Card(dcc.Graph(figure=fig_dd), body=True), width=12, className="mb-4"),
        dbc.Col(dbc.Card(dcc.Graph(figure=fig_heat), body=True), width=12)
    ])
    
    return html.Div([kpi_row, row_1, row_2])

if __name__ == "__main__":
    app.run(debug=True, port=8050)
